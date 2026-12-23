<script lang="ts">
	import { page } from "$app/state";
	import { fetched, isCurve, type Curve, type Series } from "#lib/api.js";
	import { day, moment, reading } from "#lib/format.js";
	import * as Alert from "#lib/components/ui/alert/index.js";
	import * as Table from "#lib/components/ui/table/index.js";
	import { Button } from "#lib/components/ui/button/index.js";
	import { Skeleton } from "#lib/components/ui/skeleton/index.js";
	import SeriesChart from "#lib/components/series-chart.svelte";
	import CircleAlertIcon from "@lucide/svelte/icons/circle-alert";
	import ChevronLeftIcon from "@lucide/svelte/icons/chevron-left";

	const SPANS = [7, 90] as const;
	const NAMES: Record<Series, string> = {
		temperature: "Temperature",
		storage: "Storage",
		memory: "Memory",
		load: "Load",
		fan: "Fan",
	};

	let { data } = $props();

	let address = $state<string | null>(null);
	let curve = $state.raw<Curve | null>(null);
	let received = $state(Date.now());
	let problem = $state<string | null>(null);

	const name = $derived(NAMES[data.series]);
	const days = $derived(
		address !== null && new URLSearchParams(address).get("days") === "90" ? 90 : 7,
	);

	$effect(() => {
		address = page.url.search;
	});

	$effect(() => {
		if (address === null) return;
		const controller = new AbortController();
		curve = null;
		problem = null;
		fetched(`/api/monitor/${data.series}?days=${days}`, isCurve, controller.signal)
			.then((found) => {
				curve = found;
				received = Date.now();
			})
			.catch((error: unknown) => {
				if (!controller.signal.aborted) {
					problem = error instanceof Error ? error.message : "The series could not be read.";
				}
			});
		return () => controller.abort();
	});
</script>

<svelte:head>
	<title>{name} · Monitor · Home platform</title>
</svelte:head>

<div class="flex flex-col gap-6 p-4 md:p-6">
	<a
		href="/monitor"
		class="inline-flex items-center gap-1 self-start text-sm text-muted-foreground underline-offset-4 hover:underline focus-visible:underline"
	>
		<ChevronLeftIcon class="size-4" aria-hidden="true" />
		Back to the live gauges
	</a>

	<div class="flex flex-wrap items-end justify-between gap-3">
		<div class="flex flex-col gap-1">
			<h1 class="text-2xl font-semibold text-balance">{name}</h1>
			<p class="text-sm text-muted-foreground">The last {days} days, read on request.</p>
		</div>
		<nav aria-label="Range" class="flex gap-1 rounded-md border p-0.5">
			{#each SPANS as span (span)}
				<Button
					href={span === 7 ? `/monitor/${data.series}` : `/monitor/${data.series}?days=${span}`}
					variant={span === days ? "secondary" : "ghost"}
					size="sm"
					aria-current={span === days ? "page" : undefined}
				>
					{span} days
				</Button>
			{/each}
		</nav>
	</div>

	{#if problem}
		<Alert.Root variant="destructive">
			<CircleAlertIcon />
			<Alert.Title>The series could not be read</Alert.Title>
			<Alert.Description>{problem} Reload the page to try again.</Alert.Description>
		</Alert.Root>
	{/if}

	{#if curve === null}
		{#if !problem}
			<Skeleton class="h-56" aria-hidden="true" />
		{/if}
	{:else if curve.runs.length === 0}
		<p class="text-sm text-muted-foreground">{curve.note ?? "no history recorded yet"}</p>
	{:else}
		<figure class="flex flex-col gap-2">
			<div class="grid grid-cols-[auto_1fr] gap-x-3">
				<div
					class="flex flex-col justify-between text-right text-xs text-muted-foreground tabular-nums"
					aria-hidden="true"
				>
					<span>{curve.high === null ? "" : reading(curve.series, curve.high)}</span>
					<span>{curve.low === null ? "" : reading(curve.series, curve.low)}</span>
				</div>
				<SeriesChart {curve} until={received} label={name} class="h-48 border-y border-border" />
				<div></div>
				<div class="flex justify-between text-xs text-muted-foreground" aria-hidden="true">
					<span>{day(new Date(received - curve.span_seconds * 1000).toISOString())}</span>
					<span>now</span>
				</div>
			</div>
			<figcaption class="text-sm text-muted-foreground">
				{#if curve.last}Recorded until {moment(curve.last)}.{/if}
				{#if curve.caption}Shows {curve.caption}.{/if}
				The line breaks wherever nothing was recorded.
			</figcaption>
		</figure>

		<section aria-labelledby="gaps-heading" class="flex flex-col gap-3">
			<h2 id="gaps-heading" class="text-lg font-semibold">Gaps</h2>
			{#if curve.gaps.length === 0}
				<p class="text-sm text-muted-foreground">The record has no gap in this range.</p>
			{:else}
				<Table.Root>
					<Table.Header>
						<Table.Row>
							<Table.Head scope="col">From</Table.Head>
							<Table.Head scope="col">To</Table.Head>
							<Table.Head scope="col">Why the line breaks</Table.Head>
						</Table.Row>
					</Table.Header>
					<Table.Body>
						{#each curve.gaps as gap (gap.start)}
							<Table.Row>
								<Table.Cell class="tabular-nums">{moment(gap.start)}</Table.Cell>
								<Table.Cell class="tabular-nums">{moment(gap.end)}</Table.Cell>
								<Table.Cell class="whitespace-normal">{gap.label}</Table.Cell>
							</Table.Row>
						{/each}
					</Table.Body>
				</Table.Root>
			{/if}
		</section>
	{/if}
</div>
