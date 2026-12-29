// 走读、住校和暂未选择是三种不同的表单状态。
export function residenceError(value) {
  if (value?.residence_type === 'day') return ''
  if (value?.residence_type !== 'boarding') return '请选择走读或住校'
  return value.dorm_number?.trim() ? '' : '请填写宿舍号'
}

export function residencePayload(value) {
  if (value.residence_type === 'day') return { residence_type: 'day' }
  return { residence_type: 'boarding', dorm_number: value.dorm_number.trim() }
}
