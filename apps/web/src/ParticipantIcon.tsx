const paths = {
  wallet: 'M4 6h14a2 2 0 0 1 2 2v11H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h12v2 M20 11h-6v5h6',
  program: 'M4 6h16v14H4z M8 3v5 M16 3v5 M4 11h16 M8 15h3',
  top: 'M7 3h10v5a5 5 0 0 1-10 0z M7 5H4v2a4 4 0 0 0 4 4 M17 5h3v2a4 4 0 0 1-4 4 M12 13v5 M8 21h8 M9 18h6',
  scan: 'M3 8V3h5 M16 3h5v5 M21 16v5h-5 M8 21H3v-5 M7 7h3v3H7z M14 7h3v3h-3z M7 14h3v3H7z M14 14h3v3',
  post: 'M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z M10 9l5 3-5 3z',
  ticket: 'M3 6h18v4a2 2 0 0 0 0 4v4H3v-4a2 2 0 0 0 0-4z M15 7v2 M15 11v2 M15 15v2',
  help: 'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0z M9.5 9a2.6 2.6 0 1 1 4 2.2c-1.1.7-1.5 1.1-1.5 2.8 M12 17h.01',
  refresh: 'M20 7v5h-5 M4 17v-5h5 M5.1 8a7.5 7.5 0 0 1 12.4-2L20 9 M4 15l2.5 3A7.5 7.5 0 0 0 19 16',
  next: 'm9 6 6 6-6 6',
  back: 'm15 6-6 6 6 6',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0z M15.5 15.5 21 21',
  check: 'm4 12 5 5L20 6',
  close: 'm6 6 12 12 M18 6 6 18',
  coins:
    'M16 7c0 2-3.1 3.5-7 3.5S2 9 2 7s3.1-3.5 7-3.5S16 5 16 7z M2 7v4c0 2 3.1 3.5 7 3.5 M2 11v3.5c0 2 3.1 3.5 7 3.5 M22 13c0 1.7-2.7 3-6 3s-6-1.3-6-3 2.7-3 6-3 6 1.3 6 3z M10 13v4.5c0 1.7 2.7 3 6 3s6-1.3 6-3V13',
}
export function coinLabel(amount: number) {
  const last = Math.abs(amount) % 100
  if (last >= 11 && last <= 14) return 'коинов'
  if (last % 10 === 1) return 'коин'
  return last % 10 >= 2 && last % 10 <= 4 ? 'коина' : 'коинов'
}
export function ParticipantIcon({ name }: { name: keyof typeof paths }) {
  return (
    <svg
      width="22"
      height="22"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={paths[name]} />
    </svg>
  )
}
