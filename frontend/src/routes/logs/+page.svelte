<script lang="ts">
	import { goto } from "$app/navigation";
	import { page } from "$app/state";
	import { tick } from "svelte";
	import CircleAlertIcon from "@lucide/svelte/icons/circle-alert";
	import { decoded, fetched, isLines, isLogs, isWindow, type Line } from "#lib/api.js";
	import { chosen, joined, query, type Chosen } from "#lib/filter.js";
	import { clock, level, short } from "#lib/format.js";
	import { listen } from "#lib/stream.js";
	import * as Alert from "#lib/components/ui/alert/index.js";
	import { Button } from "#lib/components/ui/button/index.js";
	import LogFilters from "#lib/components/log-filters.svelte";

	const CAP = 2000;
	const SLACK = 32;

	let address = $state<string | null>(null);
	let rows = $state.raw<Line[]>([]);
	let units = $state.raw<string[]>([]);
	let atStart = $state(true);
	let loading = $state(true);
	let fetching = $state(false);
	let problem = $state<string | null>(null);
	let unavailable = $state<string | null>(null);
	let scroller = $state<HTMLElement | null>(null);
	let lines = $state<HTMLElement | null>(null);

	const choice = $derived(address === null ? null : chosen(new URLSearchParams(address)));
	const filtered = $derived(choice === null ? null : query(choice));
	const newest = $derived(choice?.newest ?? false);

	$effect(() => {
		address = page.url.search;
	});

	$effect(() => {
		const current = filtered;
		if (current === null) return;
		const controller = new AbortController();
		let last: string | null = null;
		let stop = (): void => {};
		loading = true;
		problem = null;
		fetched(`/api/logs${joined(current)}`, isLogs, controller.signal)
			.then(async (found) => {
				units = found.units;
				unavailable = found.unavailable;
				atStart = found.at_start;
				last = found.after;
				rows = found.rows;
				loading = false;
				await tick();
				if (scroller) scroller.scrollTop = newest ? 0 : scroller.scrollHeight;
				if (found.unavailable || controller.signal.aborted) return;
				stop = listen(
					() => `/api/logs/stream${last ? joined(current, ["after", last]) : joined(current)}`,
					"log",
					({ data, id }) => {
						const batch = decoded(data, isLines);
						if (!batch || batch.rows.length === 0) return;
						last = id || last;
						void arrived(batch.rows);
					},
				);
			})
			.catch((error: unknown) => {
				if (controller.signal.aborted) return;
				problem = error instanceof Error ? error.message : "The log could not be read.";
				loading = false;
			});
		return () => {
			controller.abort();
			stop();
		};
	});

	function apply(next: Chosen): void {
		const text = query(next);
		void goto(`/logs${text ? `?${text}` : ""}`, { reset: false });
	}

	function pinned(box: HTMLElement): boolean {
		return newest
			? box.scrollTop <= SLACK
			: box.scrollHeight - box.scrollTop - box.clientHeight <= SLACK;
	}

	function anchor(box: HTMLElement): HTMLElement | null {
		if (!lines) return null;
		const items = lines.children;
		let low = 0;
		let high = items.length - 1;
		let found: HTMLElement | null = null;
		while (low <= high) {
			const middle = (low + high) >> 1;
			const item = items[middle];
			if (!(item instanceof HTMLElement)) return null;
			if (item.offsetTop + item.offsetHeight > box.scrollTop) {
				found = item;
				high = middle - 1;
			} else {
				low = middle + 1;
			}
		}
		return found;
	}

	async function placed(change: () => void, follow: boolean): Promise<void> {
		const box = scroller;
		if (!box) {
			change();
			return;
		}
		const stuck = follow && pinned(box);
		const held = stuck ? null : anchor(box);
		const before = held?.offsetTop ?? 0;
		change();
		await tick();
		if (stuck) box.scrollTop = newest ? 0 : box.scrollHeight;
		else if (held?.isConnected) box.scrollTop += held.offsetTop - before;
	}

	function arrived(batch: Line[]): Promise<void> {
		return placed(() => {
			const merged = newest ? [...batch.toReversed(), ...rows] : [...rows, ...batch];
			if (merged.length > CAP) atStart = false;
			rows = newest ? merged.slice(0, CAP) : merged.slice(-CAP);
		}, true);
	}

	async function older(): Promise<void> {
		const oldest = newest ? rows.at(-1) : rows[0];
		if (!oldest || filtered === null) return;
		fetching = true;
		try {
			const found = await fetched(
				`/api/logs/older${joined(filtered, ["before", oldest.cursor])}`,
				isLines,
			);
			await placed(() => {
				rows = newest ? [...rows, ...found.rows] : [...found.rows, ...rows];
				atStart = found.at_start;
			}, false);
		} catch (error) {
			problem = error instanceof Error ? error.message : "Older lines could not be read.";
		} finally {
			fetching = false;
		}
	}

	function clicked(body: HTMLElement): () => void {
		const listener = (event: MouseEvent): void => void around(event);
		body.addEventListener("click", listener);
		return () => body.removeEventListener("click", listener);
	}

	const suffix = $derived(newest ? "&order=newest" : "");

	function moment(at: string): string {
		return `/logs/around?at=${encodeURIComponent(at)}${suffix}`;
	}

	async function around(event: MouseEvent): Promise<void> {
		if (!(event.target instanceof Element)) return;
		if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
		const link = event.target.closest("a[data-at]");
		const at = link?.getAttribute("data-at");
		if (!at) return;
		event.preventDefault();
		const extra: [string, string][] = newest ? [["order", "newest"]] : [];
		try {
			const window = await fetched(`/api/logs/around${joined("", ["at", at], ...extra)}`, isWindow);
			await goto(`/logs?${window.query}`, { reset: false });
		} catch (error) {
			problem = error instanceof Error ? error.message : "That moment could not be opened.";
		}
	}
</script>

{#snippet more()}
	{#if !atStart && rows.length > 0}
		<div class="flex justify-center p-2">
			<Button variant="outline" size="sm" disabled={fetching} onclick={older}>
				{fetching ? "Loading…" : "Load older lines"}
			</Button>
		</div>
	{/if}
{/snippet}

<div class="flex min-h-0 flex-1 flex-col gap-3 p-4 md:p-6">
	<h1 class="text-2xl font-semibold">Logs</h1>

	{#if choice}
		<LogFilters {choice} {units} {apply} />
	{/if}

	{#if problem}
		<Alert.Root variant="destructive">
			<CircleAlertIcon />
			<Alert.Title>The log could not be read</Alert.Title>
			<Alert.Description>{problem} Reload the page to try again.</Alert.Description>
		</Alert.Root>
	{/if}

	{#if unavailable}
		<Alert.Root variant="destructive">
			<CircleAlertIcon />
			<Alert.Title>The journal is not available</Alert.Title>
			<Alert.Description>{unavailable}</Alert.Description>
		</Alert.Root>
	{:else}
		<div
			bind:this={scroller}
			class="log-scroller min-h-0 flex-1 overflow-auto rounded-md border"
			role="region"
			aria-label="Journal"
			aria-busy={loading}
		>
			{#if !newest}
				{@render more()}
			{/if}
			<div role="table" aria-label="Journal lines" class="font-mono text-xs">
				<div role="rowgroup" class="sticky top-0 z-10 border-b bg-background text-muted-foreground max-md:sr-only">
					<div role="row" class="log-row font-sans font-medium">
						<span role="columnheader">Time</span>
						<span role="columnheader">Level</span>
						<span role="columnheader">Unit</span>
						<span role="columnheader">Message</span>
					</div>
				</div>
				<div role="rowgroup" translate="no" bind:this={lines} data-order={newest ? "newest" : "oldest"} {@attach clicked}>
					{#each rows as row (row.cursor)}
						<div
							role="row"
							class="log-row"
							data-priority={row.priority}
							data-kind={row.kind}
							data-boot={row.boot_start || undefined}
						>
							<span role="cell"><a href={moment(row.at)} data-at={row.at} title="Everything around this time">{clock(row.at)}</a></span>
							<span role="cell" class="log-level">{level(row.priority)}</span>
							<span role="cell" class="log-unit" title={row.unit}>{short(row.unit)}</span>
							<span role="cell" class="log-message">{row.message}</span>
						</div>
					{/each}
				</div>
			</div>
			{#if !loading && rows.length === 0}
				<p class="p-6 text-center text-sm text-muted-foreground">
					No journal line matches these filters.
					<a href="/logs" class="underline underline-offset-4 hover:text-foreground">Clear the filters</a>
				</p>
			{/if}
			{#if newest}
				{@render more()}
			{/if}
		</div>
	{/if}
</div>
