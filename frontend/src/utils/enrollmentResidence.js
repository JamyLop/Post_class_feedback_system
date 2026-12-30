// 走读、住校和暂未选择是三种不同的表单状态。
export function residenceError(value) {
  if (value?.residence_type === 'day') return ''
  if (value?.residence_type !== 'boarding') return '请选择走读或住校'
  if (value.selectBed && (!value.room_id || !value.bed)) return '请选择宿舍和床位'
  return value.dorm_number?.trim() ? '' : '请填写宿舍号'
}

export function residencePayload(value) {
  if (value.residence_type === 'day') return { residence_type: 'day' }
  const payload = { residence_type: 'boarding', dorm_number: value.dorm_number.trim() }
  if (value.selectBed) Object.assign(payload, { room_id: value.room_id, bed: value.bed })
  return payload
}
