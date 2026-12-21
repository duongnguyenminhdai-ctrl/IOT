export function getEventCategory(type) {
  if (!type) return 'LOITERING';
  if (type === 'DOOR_BREACH' || type === 'DOOR_OPEN' || type === 'UNEXPECTED_DOOR_OPEN') {
    return 'DOOR';
  }
  if (type === 'MANUAL_ALARM' || type === 'PANIC_BUTTON' || type === 'PANIC') {
    return 'PANIC';
  }
  return 'LOITERING';
}

export function getEventMeta(type) {
  switch (type) {
    case 'LOITERING':
      return {
        category: 'LOITERING',
        badgeLabel: 'Lảng vảng',
        titleLabel: 'Lảng vảng trước cửa',
        badgeClass: 'is-loitering',
      };
    case 'DOOR_BREACH':
      return {
        category: 'DOOR',
        badgeLabel: 'Mở cửa',
        titleLabel: 'Cạy mở cửa trái phép',
        badgeClass: 'is-door',
      };
    case 'DOOR_OPEN':
      return {
        category: 'DOOR',
        badgeLabel: 'Mở cửa',
        titleLabel: 'Cửa đang mở',
        badgeClass: 'is-door',
      };
    case 'UNEXPECTED_DOOR_OPEN':
      return {
        category: 'DOOR',
        badgeLabel: 'Mở cửa lạ',
        titleLabel: 'Mở cửa bất thường',
        badgeClass: 'is-door',
      };
    case 'PANIC_BUTTON':
      return {
        category: 'PANIC',
        badgeLabel: 'Khẩn cấp',
        titleLabel: 'Nút nhấn khẩn GPIO 15',
        badgeClass: 'is-manual',
      };
    case 'PANIC':
    case 'MANUAL_ALARM':
      return {
        category: 'PANIC',
        badgeLabel: 'Khẩn cấp',
        titleLabel: 'Báo động khẩn cấp',
        badgeClass: 'is-manual',
      };
    default:
      return {
        category: 'LOITERING',
        badgeLabel: type || 'Sự cố',
        titleLabel: type || 'Sự cố an ninh',
        badgeClass: 'is-loitering',
      };
  }
}

