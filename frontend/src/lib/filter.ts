export type Include = "exact" | "severe" | "mild";

export type Chosen = {
	unit: string[];
	level: string;
	include: Include;
	newest: boolean;
	first: string;
	last: string;
	start: string;
	end: string;
	search: string;
};

export const INCLUDES: { value: Include; label: string }[] = [
	{ value: "exact", label: "Only this level" },
	{ value: "severe", label: "And more severe" },
	{ value: "mild", label: "And less severe" },
];

function include(value: string | null): Include {
	return value === "severe" || value === "mild" ? value : "exact";
}

export function chosen(params: URLSearchParams): Chosen {
	return {
		unit: params.getAll("unit"),
		level: params.get("level") ?? "",
		include: include(params.get("include")),
		newest: params.get("order") === "newest",
		first: params.get("first") ?? "",
		last: params.get("last") ?? "",
		start: params.get("start") ?? "",
		end: params.get("end") ?? "",
		search: params.get("search") ?? "",
	};
}

export function query(choice: Chosen): string {
	const params = new URLSearchParams();
	for (const unit of choice.unit) params.append("unit", unit);
	if (choice.level) {
		params.set("level", choice.level);
		params.set("include", choice.include);
	}
	if (choice.newest) params.set("order", "newest");
	const rest: [string, string][] = [
		["first", choice.first],
		["last", choice.last],
		["start", choice.start],
		["end", choice.end],
		["search", choice.search],
	];
	for (const [name, value] of rest) if (value) params.set(name, value);
	return params.toString();
}

export function joined(base: string, ...extra: [string, string][]): string {
	const params = new URLSearchParams(base);
	for (const [name, value] of extra) params.set(name, value);
	const text = params.toString();
	return text ? `?${text}` : "";
}
