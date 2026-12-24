<script lang="ts">
	import {
		fetched,
		isSleep,
		posted,
		WEEKDAYS,
		type Sleep,
		type SleepWindow,
		type Weekday,
	} from "#lib/api.js";
	import { beforeNavigate } from "$app/navigation";
	import { hhmm, weekly } from "#lib/format.js";
	import * as Alert from "#lib/components/ui/alert/index.js";
	import * as Field from "#lib/components/ui/field/index.js";
	import * as ToggleGroup from "#lib/components/ui/toggle-group/index.js";
	import { Button } from "#lib/components/ui/button/index.js";
	import { Input } from "#lib/components/ui/input/index.js";
	import { Skeleton } from "#lib/components/ui/skeleton/index.js";
	import { Switch } from "#lib/components/ui/switch/index.js";
	import { toast } from "svelte-sonner";
	import CircleAlertIcon from "@lucide/svelte/icons/circle-alert";

	const NAMES: Record<Weekday, string> = {
		monday: "Monday",
		tuesday: "Tuesday",
		wednesday: "Wednesday",
		thursday: "Thursday",
		friday: "Friday",
		saturday: "Saturday",
		sunday: "Sunday",
	};

	let current = $state.raw<Sleep | null>(null);
	let problem = $state<string | null>(null);
	let refused = $state<string | null>(null);
	let saving = $state(false);
	let enabled = $state(false);
	let days = $state<string[]>([]);
	let start = $state("23:00");
	let end = $state("06:30");

	const locked = $derived(current === null || !current.controls || saving);
	const missing = $derived(enabled && days.length === 0);
	const dirty = $derived(
		current !== null && JSON.stringify(drafted()) !== JSON.stringify(current.schedule.sleep),
	);

	let nights = $state<HTMLElement | null>(null);

	beforeNavigate((navigation) => {
		if (!dirty || saving) return;
		if (navigation.type === "leave") {
			navigation.cancel();
			return;
		}
		if (!confirm("Leave without saving the schedule?")) navigation.cancel();
	});

	function shown(found: Sleep): void {
		current = found;
		const window = found.schedule.sleep;
		enabled = window !== null;
		if (window !== null) {
			days = [...window.days];
			start = hhmm(window.start);
			end = hhmm(window.end);
		}
	}

	$effect(() => {
		const controller = new AbortController();
		fetched("/api/settings/power", isSleep, controller.signal)
			.then((found) => {
				shown(found);
				problem = null;
			})
			.catch((error: unknown) => {
				if (!controller.signal.aborted) {
					problem = error instanceof Error ? error.message : "The schedule could not be read.";
				}
			});
		return () => controller.abort();
	});

	function drafted(): SleepWindow | null {
		if (!enabled) return null;
		return {
			days: WEEKDAYS.filter((day) => days.includes(day)),
			start: `${start}:00`,
			end: `${end}:00`,
		};
	}

	async function save(event: SubmitEvent): Promise<void> {
		event.preventDefault();
		if (missing) {
			nights?.querySelector("button")?.focus();
			return;
		}
		saving = true;
		refused = null;
		const payload = { sleep: drafted() };
		try {
			shown(await posted("/api/settings/power", payload, isSleep));
			toast.success("Schedule saved");
		} catch (error) {
			refused = error instanceof Error ? error.message : "The schedule could not be saved.";
		} finally {
			saving = false;
		}
	}

	function coming(found: Sleep): string {
		if (found.next === null) return "Nothing scheduled";
		return found.next.change === "wake"
			? `Awake again ${weekly(found.next.at)}`
			: `Asleep from ${weekly(found.next.at)}`;
	}

	function awake(times: string[] | null): string {
		if (times === null) return "unknown";
		if (times.length === 0) return "none — every window may sleep";
		return `${times.map(hhmm).join(", ")} — never slept through`;
	}
</script>

<div class="flex max-w-2xl flex-col gap-6 p-4 md:p-6">
	<div class="flex flex-col gap-1">
		<h1 class="text-2xl font-semibold text-balance">Power</h1>
		<p class="text-sm text-muted-foreground">
			When the Pi is allowed to switch itself off, and when it comes back.
		</p>
	</div>

	{#if problem}
		<Alert.Root variant="destructive">
			<CircleAlertIcon />
			<Alert.Title>The schedule could not be read</Alert.Title>
			<Alert.Description>{problem} Reload the page to try again.</Alert.Description>
		</Alert.Root>
	{/if}

	{#if current === null}
		{#if !problem}
			<Skeleton class="h-64" aria-hidden="true" />
		{/if}
	{:else}
		<dl class="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1 text-sm">
			<dt class="text-muted-foreground">Next</dt>
			<dd class="tabular-nums">{coming(current)}</dd>
			<dt class="text-muted-foreground">Awake at</dt>
			<dd class="tabular-nums">{awake(current.awake_at)}</dd>
		</dl>

		{#if current.unreadable}
			<Alert.Root>
				<CircleAlertIcon />
				<Alert.Title>The times the Pi stays awake for could not be read</Alert.Title>
				<Alert.Description>
					Nothing will be slept until it can: {current.unreadable}
				</Alert.Description>
			</Alert.Root>
		{/if}

		<form onsubmit={save} aria-labelledby="schedule-heading" class="flex flex-col gap-6">
			<h2 id="schedule-heading" class="text-lg font-semibold">Schedule</h2>
			<Field.Group>
				<Field.Field orientation="horizontal">
					<Switch id="power-enabled" bind:checked={enabled} disabled={locked} />
					<Field.Label for="power-enabled">Switch off on a schedule</Field.Label>
				</Field.Field>

				<Field.Set disabled={locked || !enabled}>
					<Field.Legend variant="label">Nights it starts on</Field.Legend>
					<ToggleGroup.Root
						type="multiple"
						variant="outline"
						size="sm"
						bind:value={days}
						bind:ref={nights}
						disabled={locked || !enabled}
						class="flex-wrap"
						aria-describedby={missing ? "power-days-error" : undefined}
					>
						{#each WEEKDAYS as day (day)}
							<ToggleGroup.Item value={day} aria-label={NAMES[day]}>
								{NAMES[day].slice(0, 3)}
							</ToggleGroup.Item>
						{/each}
					</ToggleGroup.Root>
					{#if missing}
						<Field.Error id="power-days-error">Pick at least one night.</Field.Error>
					{/if}
				</Field.Set>

				<Field.Set disabled={locked || !enabled}>
					<Field.Legend variant="label">Window</Field.Legend>
					<div class="flex flex-wrap gap-4">
						<Field.Field class="w-auto">
							<Field.Label for="power-start">Off at</Field.Label>
							<Input
								id="power-start"
								name="start"
								type="time"
								autocomplete="off"
								required
								bind:value={start}
								disabled={locked || !enabled}
								class="w-32"
							/>
						</Field.Field>
						<Field.Field class="w-auto">
							<Field.Label for="power-end">Back at</Field.Label>
							<Input
								id="power-end"
								name="end"
								type="time"
								autocomplete="off"
								required
								bind:value={end}
								disabled={locked || !enabled}
								class="w-32"
							/>
						</Field.Field>
					</div>
				</Field.Set>
			</Field.Group>

			{#if refused}
				<Alert.Root variant="destructive" aria-live="polite">
					<CircleAlertIcon />
					<Alert.Title>The schedule was not saved</Alert.Title>
					<Alert.Description>{refused}</Alert.Description>
				</Alert.Root>
			{/if}

			{#if current.controls}
				<Button type="submit" class="self-start" disabled={saving}>
					{saving ? "Saving…" : "Save schedule"}
				</Button>
			{:else}
				<p class="text-sm text-muted-foreground">
					Read-only. Open through the tailnet to change this.
				</p>
			{/if}

			<p class="text-sm text-muted-foreground">
				While the window is in effect the Pi is off, so this page is unreachable and nothing
				runs. The window may not cover a time in <code translate="no">[sleep] awake_at</code>, and a save that
				would is refused.
			</p>
		</form>
	{/if}
</div>
