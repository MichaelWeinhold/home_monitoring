<script lang="ts">
	import { decoded, fetched, isDials, type Curve, type Dial, type GaugeLevel } from "#lib/api.js";
	import { moment, reading } from "#lib/format.js";
	import { listen } from "#lib/stream.js";
	import * as Alert from "#lib/components/ui/alert/index.js";
	import * as Card from "#lib/components/ui/card/index.js";
	import { Badge, type BadgeVariant } from "#lib/components/ui/badge/index.js";
	import { Skeleton } from "#lib/components/ui/skeleton/index.js";
	import SeriesChart from "#lib/components/series-chart.svelte";
	import CircleAlertIcon from "@lucide/svelte/icons/circle-alert";
	import ChevronRightIcon from "@lucide/svelte/icons/chevron-right";

	const TONE: Record<GaugeLevel, BadgeVariant> = {
		ok: "secondary",
		warn: "outline",
		alert: "destructive",
		unknown: "outline",
	};

	let gauges = $state.raw<Dial[] | null>(null);
	let received = $state(Date.now());
	let problem = $state<string | null>(null);

	$effect(() => {
		const controller = new AbortController();
		fetched("/api/monitor", isDials, controller.signal)
			.then((found) => {
				gauges = found.gauges;
				received = Date.now();
				problem = null;
			})
			.catch((error: unknown) => {
				if (!controller.signal.aborted) {
					problem = error instanceof Error ? error.message : "The gauges could not be read.";
				}
			});
		const stop = listen(
			() => "/api/monitor/stream",
			"gauges",
			({ data }) => {
				const next = decoded(data, isDials);
				if (next) {
					gauges = next.gauges;
					received = Date.now();
				}
			},
		);
		return () => {
			controller.abort();
			stop();
		};
	});
</script>

{#snippet history(curve: Curve, label: string)}
	{#if curve.runs.length > 0}
		<SeriesChart {curve} until={received} {label} class="h-12" />
		<p class="flex justify-between text-xs text-muted-foreground tabular-nums">
			{#if curve.low !== null && curve.high !== null}
				<span>{reading(curve.series, curve.low)} – {reading(curve.series, curve.high)}</span>
			{/if}
			{#if curve.last}
				<span>recorded until {moment(curve.last)}</span>
			{/if}
		</p>
	{:else}
		<p class="text-xs text-muted-foreground">{curve.note ?? "no history recorded yet"}</p>
	{/if}
	{#if curve.caption}
		<p class="text-xs text-muted-foreground">Shows {curve.caption}.</p>
	{/if}
	<a
		href={`/monitor/${curve.series}`}
		class="inline-flex items-center gap-1 self-start text-sm font-medium underline-offset-4 hover:underline focus-visible:underline"
	>
		Last 7 and 90 days
		<ChevronRightIcon class="size-4" aria-hidden="true" />
	</a>
{/snippet}

<div class="flex flex-col gap-6 p-4 md:p-6">
	<div class="flex flex-col gap-1">
		<h1 class="text-2xl font-semibold text-balance">Monitor</h1>
		<p class="text-sm text-muted-foreground">
			The Pi’s readings, live, each with its last 24 hours. A break in a line is a gap in the
			record; hover it for the reason.
		</p>
	</div>

	{#if problem}
		<Alert.Root variant="destructive">
			<CircleAlertIcon />
			<Alert.Title>The gauges could not be read</Alert.Title>
			<Alert.Description>{problem} Reload the page to try again.</Alert.Description>
		</Alert.Root>
	{/if}

	{#if gauges === null}
		{#if !problem}
			<div class="grid gap-3 sm:grid-cols-2 xl:grid-cols-3" aria-hidden="true">
				{#each { length: 6 }, index (index)}
					<Skeleton class="h-36" />
				{/each}
			</div>
		{/if}
	{:else}
		<ul class="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
			{#each gauges as gauge (gauge.label)}
				<li class="contents">
					<Card.Root size="sm" class="min-w-0" data-level={gauge.level}>
						<Card.Header>
							<Card.Description>{gauge.label}</Card.Description>
							<Card.Title class="text-2xl tabular-nums">{gauge.value}</Card.Title>
							<Card.Action>
								<Badge variant={TONE[gauge.level]}>{gauge.level}</Badge>
							</Card.Action>
						</Card.Header>
						<Card.Content class="flex flex-col gap-3">
							{#if gauge.detail}
								<p class="text-sm break-words text-muted-foreground">{gauge.detail}</p>
							{/if}
							{#if gauge.curve}
								{@render history(gauge.curve, gauge.label)}
							{/if}
						</Card.Content>
					</Card.Root>
				</li>
			{/each}
		</ul>
	{/if}
</div>
