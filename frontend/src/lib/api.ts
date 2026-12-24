export type BusState = "online" | "offline" | "degraded";
export type Kind = "lifecycle" | "action" | "alert" | "power";
export type Verb = "start" | "stop" | "restart";

export type Failure = { reason: string; acted: boolean };

export type Service = {
	name: string;
	state: BusState;
	detail: string;
	at: string | null;
};

export type Secret = {
	name: string;
	store: string;
	shared: boolean;
	required: boolean;
};

export type UnitRow = {
	name: string;
	service: string | null;
	bus: BusState | null;
	credentials: Secret[];
	verbs: Verb[];
	reading: string;
	attention: boolean;
	load: string | null;
	active: string | null;
	sub: string | null;
	restarts: number | null;
	uptime_seconds: number | null;
};

export type Status = {
	services: Service[];
	unreachable: string | null;
	units: UnitRow[];
	unread: string | null;
	controls: boolean;
};

export type Done = {
	unit: string;
	verb: Verb;
	result: string;
	state: string;
	reason: string;
};

export type Line = {
	cursor: string;
	at: string;
	unit: string;
	priority: number;
	message: string;
	kind: Kind | null;
	boot_start: boolean;
};

export type Lines = { rows: Line[]; at_start: boolean };

export type Logs = Lines & {
	after: string | null;
	unavailable: string | null;
	units: string[];
};

export type Window = { query: string };

export const SERIES = ["temperature", "storage", "memory", "load", "fan"] as const;
export type Series = (typeof SERIES)[number];
export type GaugeLevel = "ok" | "warn" | "alert" | "unknown";

export type Point = { at: string; value: number };
export type Gap = { start: string; end: string; label: string };

export type Curve = {
	series: Series;
	span_seconds: number;
	note: string | null;
	caption: string;
	runs: Point[][];
	gaps: Gap[];
	low: number | null;
	high: number | null;
	last: string | null;
};

export type Dial = {
	label: string;
	value: string;
	detail: string;
	level: GaugeLevel;
	curve: Curve | null;
};

export type Dials = { gauges: Dial[] };

export type Span = {
	seconds: number;
	bounded: boolean;
	last_alive: string | null;
	bound: string | null;
};

export type Run = {
	identity: string;
	reason: string;
	started: string | null;
	running: boolean;
	up: Span | null;
	off: Span | null;
	query: string | null;
	pruned: boolean;
	snapshot: boolean;
};

export type Runs = {
	rows: Run[];
	note: string | null;
	archived: number | null;
};

export const WEEKDAYS = [
	"monday",
	"tuesday",
	"wednesday",
	"thursday",
	"friday",
	"saturday",
	"sunday",
] as const;
export type Weekday = (typeof WEEKDAYS)[number];

export type SleepWindow = { days: Weekday[]; start: string; end: string };
export type Schedule = { sleep: SleepWindow | null };
export type Next = { change: "sleep" | "wake"; at: string };

export type Sleep = {
	schedule: Schedule;
	next: Next | null;
	awake_at: string[] | null;
	unreadable: string | null;
	controls: boolean;
};

export type Rules = { level: string; allowed: string[] };
export type Choice = { rule: string; label: string };
export type Notifying = { rules: Rules; choices: Choice[]; controls: boolean };

type Guard<T> = (value: unknown) => value is T;

const BUS_STATES: readonly string[] = ["online", "offline", "degraded"];
const KINDS: readonly string[] = ["lifecycle", "action", "alert", "power"];
const VERBS: readonly string[] = ["start", "stop", "restart"];
const GAUGE_LEVELS: readonly string[] = ["ok", "warn", "alert", "unknown"];
const CHANGES: readonly string[] = ["sleep", "wake"];

function record(value: unknown): value is Record<string, unknown> {
	return typeof value === "object" && value !== null && !Array.isArray(value);
}

function text(value: unknown): value is string {
	return typeof value === "string";
}

function maybeText(value: unknown): value is string | null {
	return value === null || text(value);
}

function maybeNumber(value: unknown): value is number | null {
	return value === null || typeof value === "number";
}

function flag(value: unknown): value is boolean {
	return typeof value === "boolean";
}

function number(value: unknown): value is number {
	return typeof value === "number";
}

function oneOf<T extends string>(choices: readonly T[]): Guard<T> {
	const allowed: readonly string[] = choices;
	return (value: unknown): value is T => text(value) && allowed.includes(value);
}

function orNull<T>(guard: Guard<T>): Guard<T | null> {
	return (value: unknown): value is T | null => value === null || guard(value);
}

function listOf<T>(guard: Guard<T>): Guard<T[]> {
	return (value: unknown): value is T[] => Array.isArray(value) && value.every(guard);
}

function busState(value: unknown): value is BusState {
	return text(value) && BUS_STATES.includes(value);
}

function verb(value: unknown): value is Verb {
	return text(value) && VERBS.includes(value);
}

export function isFailure(value: unknown): value is Failure {
	return record(value) && text(value.reason) && typeof value.acted === "boolean";
}

function isService(value: unknown): value is Service {
	return (
		record(value) &&
		text(value.name) &&
		busState(value.state) &&
		text(value.detail) &&
		maybeText(value.at)
	);
}

function isSecret(value: unknown): value is Secret {
	return (
		record(value) &&
		text(value.name) &&
		text(value.store) &&
		typeof value.shared === "boolean" &&
		typeof value.required === "boolean"
	);
}

function isUnitRow(value: unknown): value is UnitRow {
	return (
		record(value) &&
		text(value.name) &&
		maybeText(value.service) &&
		(value.bus === null || busState(value.bus)) &&
		listOf(isSecret)(value.credentials) &&
		listOf(verb)(value.verbs) &&
		text(value.reading) &&
		typeof value.attention === "boolean" &&
		maybeText(value.load) &&
		maybeText(value.active) &&
		maybeText(value.sub) &&
		maybeNumber(value.restarts) &&
		maybeNumber(value.uptime_seconds)
	);
}

export function isStatus(value: unknown): value is Status {
	return (
		record(value) &&
		listOf(isService)(value.services) &&
		maybeText(value.unreachable) &&
		listOf(isUnitRow)(value.units) &&
		maybeText(value.unread) &&
		typeof value.controls === "boolean"
	);
}

export function isDone(value: unknown): value is Done {
	return (
		record(value) &&
		text(value.unit) &&
		verb(value.verb) &&
		text(value.result) &&
		text(value.state) &&
		text(value.reason)
	);
}

function isLine(value: unknown): value is Line {
	return (
		record(value) &&
		text(value.cursor) &&
		text(value.at) &&
		text(value.unit) &&
		typeof value.priority === "number" &&
		text(value.message) &&
		(value.kind === null || (text(value.kind) && KINDS.includes(value.kind))) &&
		typeof value.boot_start === "boolean"
	);
}

export function isLines(value: unknown): value is Lines {
	return record(value) && listOf(isLine)(value.rows) && typeof value.at_start === "boolean";
}

export function isLogs(value: unknown): value is Logs {
	return (
		record(value) &&
		maybeText(value.after) &&
		maybeText(value.unavailable) &&
		listOf(text)(value.units) &&
		isLines(value)
	);
}

export function isWindow(value: unknown): value is Window {
	return record(value) && text(value.query);
}

function isPoint(value: unknown): value is Point {
	return record(value) && text(value.at) && number(value.value);
}

function isGap(value: unknown): value is Gap {
	return record(value) && text(value.start) && text(value.end) && text(value.label);
}

export function isCurve(value: unknown): value is Curve {
	return (
		record(value) &&
		oneOf(SERIES)(value.series) &&
		number(value.span_seconds) &&
		maybeText(value.note) &&
		text(value.caption) &&
		listOf(listOf(isPoint))(value.runs) &&
		listOf(isGap)(value.gaps) &&
		maybeNumber(value.low) &&
		maybeNumber(value.high) &&
		maybeText(value.last)
	);
}

function isDial(value: unknown): value is Dial {
	return (
		record(value) &&
		text(value.label) &&
		text(value.value) &&
		text(value.detail) &&
		text(value.level) &&
		GAUGE_LEVELS.includes(value.level) &&
		orNull(isCurve)(value.curve)
	);
}

export function isDials(value: unknown): value is Dials {
	return record(value) && listOf(isDial)(value.gauges);
}

function isSpan(value: unknown): value is Span {
	return (
		record(value) &&
		number(value.seconds) &&
		flag(value.bounded) &&
		maybeText(value.last_alive) &&
		maybeText(value.bound)
	);
}

function isRun(value: unknown): value is Run {
	return (
		record(value) &&
		text(value.identity) &&
		text(value.reason) &&
		maybeText(value.started) &&
		flag(value.running) &&
		orNull(isSpan)(value.up) &&
		orNull(isSpan)(value.off) &&
		maybeText(value.query) &&
		flag(value.pruned) &&
		flag(value.snapshot)
	);
}

export function isRuns(value: unknown): value is Runs {
	return (
		record(value) &&
		listOf(isRun)(value.rows) &&
		maybeText(value.note) &&
		maybeNumber(value.archived)
	);
}

function isSleepWindow(value: unknown): value is SleepWindow {
	return (
		record(value) && listOf(oneOf(WEEKDAYS))(value.days) && text(value.start) && text(value.end)
	);
}

function isNext(value: unknown): value is Next {
	return record(value) && text(value.change) && CHANGES.includes(value.change) && text(value.at);
}

export function isSleep(value: unknown): value is Sleep {
	return (
		record(value) &&
		record(value.schedule) &&
		orNull(isSleepWindow)(value.schedule.sleep) &&
		orNull(isNext)(value.next) &&
		orNull(listOf(text))(value.awake_at) &&
		maybeText(value.unreadable) &&
		flag(value.controls)
	);
}

function isChoice(value: unknown): value is Choice {
	return record(value) && text(value.rule) && text(value.label);
}

export function isNotifying(value: unknown): value is Notifying {
	return (
		record(value) &&
		record(value.rules) &&
		text(value.rules.level) &&
		listOf(text)(value.rules.allowed) &&
		listOf(isChoice)(value.choices) &&
		flag(value.controls)
	);
}

export class Refused extends Error {
	readonly acted: boolean;

	constructor(reason: string, acted: boolean) {
		super(reason);
		this.acted = acted;
	}
}

async function parsed<T>(response: Response, guard: Guard<T>): Promise<T> {
	const body: unknown = await response.json().catch(() => null);
	if (!response.ok) {
		if (isFailure(body)) throw new Refused(body.reason, body.acted);
		throw new Refused(`The server answered ${response.status}.`, false);
	}
	if (!guard(body)) throw new Refused("The server answered in an unexpected shape.", false);
	return body;
}

export async function fetched<T>(path: string, guard: Guard<T>, signal?: AbortSignal): Promise<T> {
	const response = await fetch(path, {
		headers: { Accept: "application/json" },
		signal,
	});
	return parsed(response, guard);
}

export async function posted<T>(path: string, payload: object, guard: Guard<T>): Promise<T> {
	const response = await fetch(path, {
		method: "POST",
		headers: { "Content-Type": "application/json", Accept: "application/json" },
		body: JSON.stringify(payload),
	});
	return parsed(response, guard);
}

export function decoded<T>(data: string, guard: Guard<T>): T | null {
	try {
		const value: unknown = JSON.parse(data);
		return guard(value) ? value : null;
	} catch {
		return null;
	}
}
