<script lang="ts">
	import type { Curve } from "#lib/api.js";
	import { reading } from "#lib/format.js";
	import { cn } from "#lib/utils.js";

	const WIDTH = 300;
	const HEIGHT = 60;
	const PAD = 3;

	let {
		curve,
		until,
		label,
		class: className,
	}: { curve: Curve; until: number; label: string; class?: string } = $props();

	const since = $derived(until - curve.span_seconds * 1000);

	function x(at: string): number {
		const share = (new Date(at).getTime() - since) / (until - since);
		return Math.round(Math.min(1, Math.max(0, share)) * WIDTH * 10) / 10;
	}

	function y(value: number): number {
		const low = curve.low ?? value;
		const high = curve.high ?? value;
		const share = high === low ? 0.5 : (value - low) / (high - low);
		return Math.round((HEIGHT - PAD - share * (HEIGHT - 2 * PAD)) * 10) / 10;
	}

	const lines = $derived(
		curve.runs.map((run) => {
			const points = run.map((point) => `${x(point.at)},${y(point.value)}`);
			return (points.length === 1 ? [...points, ...points] : points).join(" ");
		}),
	);

	const holes = $derived(
		curve.gaps.map((gap) => {
			const left = x(gap.start);
			return { left, width: Math.max(1, x(gap.end) - left), label: gap.label };
		}),
	);

	const summary = $derived(
		curve.low === null || curve.high === null
			? `${label}: ${curve.note ?? "no readings"}`
			: `${label}: from ${reading(curve.series, curve.low)} to ${reading(curve.series, curve.high)}, ${curve.gaps.length === 1 ? "1 gap" : `${curve.gaps.length} gaps`}`,
	);
</script>

<svg
	viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
	preserveAspectRatio="none"
	role="img"
	aria-label={summary}
	class={cn("block w-full overflow-visible", className)}
>
	{#each lines as points, index (index)}
		<polyline
			{points}
			fill="none"
			stroke-width="1.5"
			stroke-linecap="round"
			stroke-linejoin="round"
			vector-effect="non-scaling-stroke"
			class="stroke-primary"
		/>
	{/each}
	{#each holes as hole, index (index)}
		<rect
			x={hole.left}
			y="0"
			width={hole.width}
			height={HEIGHT}
			fill="transparent"
			class="cursor-help"
		>
			<title>{hole.label}</title>
		</rect>
	{/each}
</svg>
