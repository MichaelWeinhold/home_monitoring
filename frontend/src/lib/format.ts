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
