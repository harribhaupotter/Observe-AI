import { formatDuration, humanize, parseApiDate, relativeTime, shortId } from './format'

describe('parseApiDate', () => {
  it('treats timestamps without a zone as UTC', () => {
    expect(parseApiDate('2026-01-01T10:00:00').toISOString()).toBe('2026-01-01T10:00:00.000Z')
  })
  it('keeps explicit offsets', () => {
    expect(parseApiDate('2026-01-01T10:00:00+05:30').toISOString()).toBe('2026-01-01T04:30:00.000Z')
  })
})

describe('relativeTime', () => {
  const now = new Date('2026-01-01T12:00:00Z')
  it.each([
    ['2026-01-01T11:59:50Z', 'just now'],
    ['2026-01-01T11:30:00Z', '30 min ago'],
    ['2026-01-01T09:00:00Z', '3 h ago'],
    ['2025-12-30T12:00:00Z', '2 d ago'],
  ])('%s -> %s', (input, expected) => {
    expect(relativeTime(input, now)).toBe(expected)
  })
  it('handles missing values', () => {
    expect(relativeTime(null, now)).toBe('—')
    expect(relativeTime('not a date', now)).toBe('—')
  })
})

describe('formatDuration', () => {
  it.each([
    [null, '—'],
    [0.25, '15 s'],
    [12.4, '12 min'],
    [60, '1 h'],
    [135, '2 h 15 min'],
  ])('%s -> %s', (input, expected) => {
    expect(formatDuration(input)).toBe(expected)
  })
})

it('humanize and shortId', () => {
  expect(humanize('restart_pod')).toBe('Restart pod')
  expect(shortId('995ae4e4-7b55-476c-aca7')).toBe('995ae4e4')
})
