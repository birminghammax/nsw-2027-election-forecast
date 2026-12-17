const DATE_AU = new Intl.DateTimeFormat("en-AU", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});

const DATETIME_AU_UTC = new Intl.DateTimeFormat("en-AU", {
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
  timeZone: "UTC",
});

/** Format an ISO YYYY-MM-DD date in Australian style (e.g. "13 Mar 2027"). */
export function formatDateAU(isoDate: string): string {
  const parsed = Date.parse(`${isoDate}T00:00:00Z`);
  if (Number.isNaN(parsed)) return isoDate;
  return DATE_AU.format(parsed);
}

/** Format an ISO UTC timestamp in Australian DD/MM/YYYY HH:mm UTC style. */
export function formatDateTimeAU(isoDateTime: string): string {
  const parsed = Date.parse(isoDateTime);
  if (Number.isNaN(parsed)) return isoDateTime;
  return `${DATETIME_AU_UTC.format(parsed)} UTC`;
}
