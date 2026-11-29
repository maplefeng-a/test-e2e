/**
 * Clamp a percentage value into the inclusive range [0, 100].
 *
 * @param {number} value Percentage value to clamp.
 * @returns {number} 0 for values below 0, 100 for values above 100,
 *   otherwise the value itself.
 */
export function clampPercent(value) {
  if (value < 0) {
    return 0;
  }
  if (value > 100) {
    return 100;
  }
  return value;
}

export default clampPercent;