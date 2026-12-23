<script lang="ts">
	import { fetched, isRuns, type Run, type Runs, type Span } from "#lib/api.js";
	import { duration, moment, plural, seconds } from "#lib/format.js";
	import * as Alert from "#lib/components/ui/alert/index.js";
	import * as Table from "#lib/components/ui/table/index.js";
	import { Badge } from "#lib/components/ui/badge/index.js";
	import { Skeleton } from "#lib/components/ui/skeleton/index.js";
	import CircleAlertIcon from "@lucide/svelte/icons/circle-alert";

	let runs = $state.raw<Runs | null>(null);
	let problem = $state<string | null>(null);

	$effect(() => {
		const controller = new AbortController();
		fetched("/api/boots", isRuns, controller.signal)
			.then((found) => {
				runs = found;
				problem = null;
			})
			.catch((error: unknown) => {
				if (!controller.signal.aborted) {
					problem = error instanceof Error ? error.message : "The boots could not be read.";
				}
			});
		return () => controller.abort();
	});

	function alive(span: Span): string {
		if (span.last_alive === null) return "";
		const bound = span.bound ? ` ${span.bound}` : "";
		return ` — last alive ${seconds(span.last_alive)}${bound}`;
	}

	function up(run: Run): string {
		if (run.up === null) return "unknown";
		if (run.running) return `${duration(run.up.seconds)} so far`;
		if (run.up.bounded) return `at least ${duration(run.up.seconds)}${alive(run.up)}`;
		return duration(run.up.seconds);
	}

	function off(run: Run): string {
		if (run.off === null) return "unknown";
		if (run.off.bounded) return `at most ${duration(run.off.seconds)}${alive(run.off)}`;
		return duration(run.off.seconds);
	}

	function depth(found: Runs): string {
		if (found.archived === null) return "The journal’s archive could not be read.";
		if (found.archived === 0) return "No earlier boot is archived; only the running boot’s logs are kept.";
		return `${plural(found.archived, "earlier boot is", "earlier boots are")} archived, besides the running one.`;
	}
</script>

<div class="flex flex-col gap-6 p-4 md:p-6">
	<div class="flex flex-col gap-1">
		<h1 class="text-2xl font-semibold text-balance">Boots</h1>
		<p class="text-sm text-muted-foreground">
			One row per boot of the Pi, newest first, with the time it ran, the time it was off
			before, and why it started.
		</p>
	</div>

	{#if problem}
		<Alert.Root variant="destructive">
			<CircleAlertIcon />
			<Alert.Title>The boots could not be read</Alert.Title>
			<Alert.Description>{problem} Reload the page to try again.</Alert.Description>
		</Alert.Root>
	{/if}

	{#if runs === null}
		{#if !problem}
			<Skeleton class="h-48" aria-hidden="true" />
		{/if}
	{:else}
		<p class="text-sm">{depth(runs)}</p>
		{#if runs.note}
			<p class="text-sm text-muted-foreground">{runs.note}</p>
		{/if}

		{#if runs.rows.length === 0}
			<p class="text-sm text-muted-foreground">No boot has been recorded yet.</p>
		{:else}
			<Table.Root>
				<Table.Header>
					<Table.Row>
						<Table.Head scope="col">Started</Table.Head>
						<Table.Head scope="col">Up</Table.Head>
						<Table.Head scope="col">Off before</Table.Head>
						<Table.Head scope="col">Why it started</Table.Head>
						<Table.Head scope="col">Logs</Table.Head>
					</Table.Row>
				</Table.Header>
				<Table.Body>
					{#each runs.rows as run (run.identity)}
						<Table.Row>
							<Table.Cell class="tabular-nums">
								<span class="flex flex-wrap items-center gap-2">
									{run.started === null ? "unknown" : moment(run.started)}
									{#if run.running}
										<Badge variant="secondary">running</Badge>
									{/if}
								</span>
							</Table.Cell>
							<Table.Cell class="whitespace-normal tabular-nums">{up(run)}</Table.Cell>
							<Table.Cell class="whitespace-normal tabular-nums">{off(run)}</Table.Cell>
							<Table.Cell class="min-w-48 whitespace-normal">{run.reason}</Table.Cell>
							<Table.Cell class="whitespace-normal">
								<span class="flex flex-col items-start gap-1">
									{#if run.pruned}
										<Badge variant="outline">logs gone</Badge>
									{:else if run.query !== null}
										<a
											href={`/logs?${run.query}`}
											class="font-medium underline-offset-4 hover:underline focus-visible:underline"
										>
											Logs of this boot
										</a>
									{/if}
									{#if run.snapshot}
										<Badge variant="outline">snapshot only</Badge>
									{/if}
								</span>
							</Table.Cell>
						</Table.Row>
					{/each}
				</Table.Body>
			</Table.Root>
			<p class="text-xs text-muted-foreground">
				“Logs gone” marks a boot whose logs the archive no longer holds. “Snapshot only” marks a
				boot whose logs end at the last snapshot taken before it stopped.
			</p>
		{/if}
	{/if}
</div>
