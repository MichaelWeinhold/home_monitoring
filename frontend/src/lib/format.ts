export const LEVELS = [
	"emergency",
	"alert",
	"critical",
	"error",
	"warning",
	"notice",
	"info",
	"debug",
] as const;

export type Level = (typeof LEVELS)[number];

const STAMP = new Intl.DateTimeFormat("sv-SE", {
	year: "numeric",
	month: "2-digit",
	day: "2-digit",
	hour: "2-digit",
	minute: "2-digit",
	second: "2-digit",
	fractionalSecondDigits: 3,
	hourCycle: "h23",
});

const MOMENT = new Intl.DateTimeFormat(undefined, {
	dateStyle: "medium",
	timeStyle: "short",
});

const RELATIVE = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });

const COUNT = new Intl.NumberFormat();

export function level(priority: number): string {
	return LEVELS[priority] ?? String(priority);
}

export function clock(at: string): string {
	return STAMP.format(new Date(at)).replace(",", ".");
}

export function moment(at: string): string {
	return MOMENT.format(new Date(at));
}

export function count(value: number): string {
	return COUNT.format(value);
}

export function ago(at: string, now: number): string {
	const seconds = Math.round((new Date(at).getTime() - now) / 1000);
	const steps: [Intl.RelativeTimeFormatUnit, number][] = [
		["day", 86400],
		["hour", 3600],
		["minute", 60],
	];
	for (const [unit, size] of steps) {
		if (Math.abs(seconds) >= size) return RELATIVE.format(Math.trunc(seconds / size), unit);
	}
	return RELATIVE.format(0, "minute");
}

export function duration(seconds: number): string {
	const minutes = Math.floor(seconds / 60);
	const days = Math.floor(minutes / 1440);
	const hours = Math.floor((minutes % 1440) / 60);
	if (days > 0) return `${days} d ${hours} h`;
	if (hours > 0) return `${hours} h ${minutes % 60} min`;
	if (minutes > 0) return `${minutes} min`;
	return `${Math.floor(seconds)} s`;
}

export function short(unit: string): string {
	return unit.endsWith(".service") ? unit.slice(0, -".service".length) : unit;
}

export function plural(amount: number, one: string, many: string): string {
	return `${count(amount)} ${amount === 1 ? one : many}`;
}

const DAY_AND_TIME = new Intl.DateTimeFormat(undefined, {
	weekday: "short",
	day: "numeric",
	month: "short",
	hour: "2-digit",
	minute: "2-digit",
	hourCycle: "h23",
});

const DATE = new Intl.DateTimeFormat(undefined, {
	day: "numeric",
	month: "short",
});

const PERCENT = new Intl.NumberFormat(undefined, {
	style: "percent",
	maximumFractionDigits: 0,
});
const ONE_PLACE = new Intl.NumberFormat(undefined, {
	minimumFractionDigits: 1,
	maximumFractionDigits: 1,
});
const TWO_PLACES = new Intl.NumberFormat(undefined, {
	minimumFractionDigits: 2,
	maximumFractionDigits: 2,
});
const WHOLE = new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 });

export function weekly(at: string): string {
	return DAY_AND_TIME.format(new Date(at));
}

export function day(at: string): string {
	return DATE.format(new Date(at));
}

const SECONDS = new Intl.DateTimeFormat(undefined, {
	hour: "2-digit",
	minute: "2-digit",
	second: "2-digit",
	hourCycle: "h23",
});

export function seconds(at: string): string {
	return SECONDS.format(new Date(at));
}

export function hhmm(at: string): string {
	return at.slice(0, 5);
}

export function reading(series: string, value: number): string {
	switch (series) {
		case "temperature":
			return `${ONE_PLACE.format(value)} °C`;
		case "storage":
		case "memory":
			return PERCENT.format(value);
		case "load":
			return TWO_PLACES.format(value);
		case "fan":
			return `${WHOLE.format(value)} rpm`;
		default:
			return count(value);
	}
}
