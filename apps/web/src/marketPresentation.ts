export function marketPrice(value: string, currency: string) {
  return new Intl.NumberFormat(undefined, {
    style: "currency", currency, minimumFractionDigits: 2, maximumFractionDigits: 2,
  }).format(Number(value));
}

const utcDateTime = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" });

export function marketTime(value: string) {
  return utcDateTime.format(new Date(value));
}

export function statusText(value: string) {
  return value.replaceAll("_", " ").toLowerCase();
}
