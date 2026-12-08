/**
 * Chao Editor - máy chủ quản lý người dùng (Google Apps Script).
 * Tạo dự án MỚI tại script.google.com (không dán chung vào script của công cụ khác),
 * dán toàn bộ file này, rồi Triển khai dạng "Ứng dụng web".
 */
var SHEET_ID = 'DIEN_ID_GOOGLE_SHEET';
var SHEET_NAME = 'Chao Editor';

var MAX_MACHINES = 2;         // số máy tối đa cho một email
var CODE_MINUTES = 10;        // mã có hiệu lực
var MAX_TRIES = 5;            // số lần nhập sai cho một mã
var MAX_PER_EMAIL = 5;        // số mã gửi cho một email mỗi ngày
var MAX_PER_DAY = 60;         // tổng số mã mỗi ngày (chống bị lợi dụng gửi mail rác)

var HEADERS = ['Email', 'Tên máy', 'Ngày đăng ký', 'Lần mở gần nhất', 'Phiên bản', 'Trạng thái'];
var ALLOW = 'Cho phép';
var BLOCK = 'Chặn';

function doPost(e) {
  var lock = LockService.getScriptLock();
  try {
    var req = JSON.parse(e.postData.contents);
    lock.waitLock(20000);
    if (req.action === 'code') return reply(sendCode(req));
    if (req.action === 'register') return reply(register(req));
    if (req.action === 'check') return reply(check(req));
    return reply({status: 'error', message: 'Yêu cầu không hợp lệ.'});
  } catch (err) {
    return reply({status: 'error', message: String(err)});
  } finally {
    lock.releaseLock();
  }
}

/** Gửi mã 6 số tới email người dùng. */
function sendCode(req) {
  var email = normalizeEmail(req.email);
  if (!email) return {status: 'invalid', message: 'Địa chỉ email không hợp lệ.'};
  var sheet = getSheet();
  if (isBlocked(sheet, email)) return {status: 'blocked', email: email};
  if (overLimit(sheet, email, clean(req.machine))) return limitReached();   // không gửi mail vô ích

  var cache = CacheService.getScriptCache();
  if (cache.get('wait:' + email)) return {status: 'error', message: 'Vừa gửi mã. Hãy đợi 1 phút rồi thử lại.'};
  var props = PropertiesService.getScriptProperties();
  var today = Utilities.formatDate(new Date(), 'Asia/Ho_Chi_Minh', 'yyyyMMdd');
  var count = JSON.parse(props.getProperty('COUNT') || '{}');
  if (count.day !== today) count = {day: today, total: 0, emails: {}};
  if (count.total >= MAX_PER_DAY || (count.emails[email] || 0) >= MAX_PER_EMAIL ||
      MailApp.getRemainingDailyQuota() < 1) {
    return {status: 'error', message: 'Đã hết lượt gửi mã hôm nay. Hãy thử lại vào ngày mai.'};
  }

  var code = String(Math.floor(Math.random() * 900000) + 100000);
  MailApp.sendEmail({
    to: email,
    name: 'Chao Editor',
    subject: 'Mã đăng nhập Chao Editor: ' + code,
    body: 'Mã đăng nhập Chao Editor của bạn là ' + code + '\n' +
      'Mã có hiệu lực trong ' + CODE_MINUTES + ' phút.\n\n' +
      'Nếu bạn không yêu cầu mã này, hãy bỏ qua thư.'
  });
  cache.put('code:' + email, JSON.stringify({code: code, tries: 0, until: Date.now() + CODE_MINUTES * 60000}),
    CODE_MINUTES * 60);
  cache.put('wait:' + email, '1', 60);
  count.total += 1;
  count.emails[email] = (count.emails[email] || 0) + 1;
  props.setProperty('COUNT', JSON.stringify(count));
  return {status: 'ok'};
}

/** Nhập đúng mã thì ghi email vào sheet. */
function register(req) {
  var email = normalizeEmail(req.email);
  var cache = CacheService.getScriptCache();
  var saved = JSON.parse(cache.get('code:' + email) || 'null');
  if (!email || !saved || Date.now() > saved.until) {
    return {status: 'invalid', message: 'Mã đã hết hạn. Hãy bấm Gửi mã lại.'};
  }
  if (String(req.code).trim() !== saved.code) {
    saved.tries += 1;
    if (saved.tries >= MAX_TRIES) cache.remove('code:' + email);
    else cache.put('code:' + email, JSON.stringify(saved), Math.max(1, Math.round((saved.until - Date.now()) / 1000)));
    return {status: 'invalid', message: 'Mã không đúng.'};
  }
  cache.remove('code:' + email);

  var machine = clean(req.machine);
  var sheet = getSheet();
  var blocked = isBlocked(sheet, email);
  var row = findRow(sheet, email, machine);
  if (!row && overLimit(sheet, email, machine)) return blocked ? {status: 'blocked', email: email} : limitReached();
  var now = new Date();
  if (row) {
    sheet.getRange(row, 4, 1, 2).setValues([[now, clean(req.version)]]);
  } else {
    sheet.appendRow([clean(email), machine, now, now, clean(req.version), blocked ? BLOCK : ALLOW]);
    var rule = SpreadsheetApp.newDataValidation().requireValueInList([ALLOW, BLOCK], true).build();
    sheet.getRange(sheet.getLastRow(), 6).setDataValidation(rule);
  }
  if (blocked) return {status: 'blocked', email: email};
  return {status: 'ok', email: email, token: sign(email, machine)};
}

/** Mỗi lần mở phần mềm: còn được dùng hay không. */
function check(req) {
  var email = String(req.email || '').toLowerCase();
  var machine = clean(req.machine);
  if (!email || req.token !== sign(email, machine)) return {status: 'invalid'};
  var sheet = getSheet();
  var row = findRow(sheet, email, machine);
  if (!row) return {status: 'invalid'};          // dòng đã bị xóa: đăng nhập lại
  sheet.getRange(row, 4, 1, 2).setValues([[new Date(), clean(req.version)]]);
  return {status: isBlocked(sheet, email) ? 'blocked' : 'ok', email: email};
}

function normalizeEmail(value) {
  var email = String(value || '').trim().toLowerCase();
  return /^[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}$/.test(email) && email.length <= 100 ? email : '';
}

function getSheet() {
  var book = SpreadsheetApp.openById(SHEET_ID);
  var sheet = book.getSheetByName(SHEET_NAME) || book.insertSheet(SHEET_NAME);
  var first = String(sheet.getRange(1, 1).getValue());
  if (first === '') {
    sheet.getRange(1, 1, 1, HEADERS.length).setValues([HEADERS]).setFontWeight('bold');
    sheet.setFrozenRows(1);
  } else if (first !== HEADERS[0]) {
    throw new Error('Tab "' + SHEET_NAME + '" đang chứa dữ liệu khác.');
  }
  return sheet;
}

function rows(sheet) {
  var last = sheet.getLastRow();
  return last < 2 ? [] : sheet.getRange(2, 1, last - 1, HEADERS.length).getValues();
}

function findRow(sheet, email, machine) {
  var data = rows(sheet);
  for (var i = 0; i < data.length; i++) {
    if (String(data[i][0]).toLowerCase() === email && String(data[i][1]) === machine) return i + 2;
  }
  return 0;
}

/** Máy này chưa đăng ký mà email đã đủ số máy. Mỗi dòng trong sheet là một máy. */
function overLimit(sheet, email, machine) {
  var names = rows(sheet).filter(function (r) {
    return String(r[0]).trim().toLowerCase() === email;
  }).map(function (r) { return String(r[1]); });
  return names.indexOf(machine) < 0 && names.length >= MAX_MACHINES;
}

function limitReached() {
  return {status: 'invalid', message: 'Email này đã dùng đủ ' + MAX_MACHINES +
    ' máy. Hãy liên hệ người quản lý phần mềm để đổi máy.'};
}

/** Chặn theo email: chỉ cần một dòng của email đó ghi "Chặn" là chặn mọi máy. */
function isBlocked(sheet, email) {
  return rows(sheet).some(function (r) {
    return String(r[0]).trim().toLowerCase() === email &&
      /^\s*(chặn|chan|block)/i.test(String(r[5]).normalize('NFC'));
  });
}

/** Chữ ký để máy người dùng chứng minh đã đăng nhập, không cần lưu mật khẩu. */
function sign(email, machine) {
  var props = PropertiesService.getScriptProperties();
  var secret = props.getProperty('SECRET');
  if (!secret) {
    secret = Utilities.getUuid() + Utilities.getUuid();
    props.setProperty('SECRET', secret);
  }
  return Utilities.base64Encode(Utilities.computeHmacSha256Signature(
    email + '|' + machine, secret, Utilities.Charset.UTF_8));
}

/** Không cho dữ liệu gửi lên biến thành công thức trong sheet. */
function clean(value) {
  var text = String(value || '').slice(0, 100);
  return /^[=+\-@]/.test(text) ? '_' + text : text;
}

function reply(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}
