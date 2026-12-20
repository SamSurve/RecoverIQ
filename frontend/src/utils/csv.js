export function neutralizeCsvCell(value) {
  const str = String(value ?? '');
  if (str && /^[=+\-@]/.test(str)) {
    return `'${str}`;
  }
  return str;
}

export function csvEscape(value) {
  const safe = neutralizeCsvCell(value);
  if (safe.includes(',') || safe.includes('"') || safe.includes('\n') || safe.includes('\r')) {
    return `"${safe.replace(/"/g, '""')}"`;
  }
  return safe;
}
