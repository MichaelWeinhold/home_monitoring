<script lang="ts">
	import { fetched, isNotifying, posted, type Notifying } from "#lib/api.js";
	import { LEVELS } from "#lib/format.js";
	import { beforeNavigate } from "$app/navigation";
	import * as Alert from "#lib/components/ui/alert/index.js";
	import * as Field from "#lib/components/ui/field/index.js";
	import * as Select from "#lib/components/ui/select/index.js";
	import { Button } from "#lib/components/ui/button/index.js";
	import { Skeleton } from "#lib/components/ui/skeleton/index.js";
	import { Switch } from "#lib/components/ui/switch/index.js";
	import { toast } from "svelte-sonner";
	import CircleAlertIcon from "@lucide/svelte/icons/circle-alert";

	let current = $state.raw<Notifying | null>(null);
	let problem = $state<string | null>(null);
	let refused = $state<string | null>(null);
	let saving = $state(false);
	let level = $state("critical");
	let allowed = $state<string[]>([]);

	const locked = $derived(current === null || !current.controls || saving);
	const dirty = $derived(
		current !== null &&
			(level !== current.rules.level ||
				current.choices.some(
					(choice) =>
						allowed.includes(choice.rule) !== current?.rules.allowed.includes(choice.rule),
				)),
	);

	beforeNavigate((navigation) => {
		if (!dirty || saving) return;
		if (navigation.type === "leave") {
			navigation.cancel();
			return;
		}
		if (!confirm("Leave without saving the notification rules?")) navigation.cancel();
	});

	function shown(found: Notifying): void {
		current = found;
		level = found.rules.level;
		allowed = [...found.rules.allowed];
	}

	$effect(() => {
		const controller = new AbortController();
		fetched("/api/settings/notifications", isNotifying, controller.signal)
			.then((found) => {
				shown(found);
				problem = null;
			})
			.catch((error: unknown) => {
				if (!controller.signal.aborted) {
					problem = error instanceof Error ? error.message : "The rules could not be read.";
				}
			});
		return () => controller.abort();
	});

	function toggle(rule: string, on: boolean): void {
		allowed = on ? [...allowed, rule] : allowed.filter((each) => each !== rule);
	}

	async function save(event: SubmitEvent): Promise<void> {
		event.preventDefault();
		if (current === null) return;
		saving = true;
		refused = null;
		const order = current.choices.map((choice) => choice.rule);
		const payload = { level, allowed: order.filter((rule) => allowed.includes(rule)) };
		try {
			shown(await posted("/api/settings/notifications", payload, isNotifying));
			toast.success("Notification rules saved");
		} catch (error) {
			refused = error instanceof Error ? error.message : "The rules could not be saved.";
		} finally {
			saving = false;
		}
	}
</script>

<div class="flex max-w-2xl flex-col gap-6 p-4 md:p-6">
	<div class="flex flex-col gap-1">
		<h1 class="text-2xl font-semibold text-balance">Notifications</h1>
		<p class="text-sm text-muted-foreground">
			What this platform is allowed to send a Telegram message about.
		</p>
	</div>

	{#if problem}
		<Alert.Root variant="destructive">
			<CircleAlertIcon />
			<Alert.Title>The rules could not be read</Alert.Title>
			<Alert.Description>{problem} Reload the page to try again.</Alert.Description>
		</Alert.Root>
	{/if}

	{#if current === null}
		{#if !problem}
			<Skeleton class="h-64" aria-hidden="true" />
		{/if}
	{:else}
		<form onsubmit={save} aria-label="Notifications" class="flex flex-col gap-6">
			<Field.Set disabled={locked}>
				<Field.Legend>Level</Field.Legend>
				<Field.Description>
					A log line at this level or worse is what a message is sent about.
				</Field.Description>
				<Field.Field orientation="horizontal" class="w-auto">
					<Field.Label for="notify-level" class="flex-none">Send at</Field.Label>
					<Select.Root type="single" bind:value={level} disabled={locked}>
						<Select.Trigger id="notify-level" class="w-36">{level}</Select.Trigger>
						<Select.Content>
							<Select.Group>
								{#each LEVELS as each (each)}
									<Select.Item value={each} label={each}>{each}</Select.Item>
								{/each}
							</Select.Group>
						</Select.Content>
					</Select.Root>
					<span class="text-sm">and worse</span>
				</Field.Field>
			</Field.Set>

			<Field.Set disabled={locked}>
				<Field.Legend>What may notify</Field.Legend>
				<Field.Description>
					Every rule allowed to send a message. One that is off sends nothing.
				</Field.Description>
				<Field.Group class="gap-3">
					{#each current.choices as choice (choice.rule)}
						<Field.Field orientation="horizontal">
							<Switch
								id={`notify-${choice.rule}`}
								checked={allowed.includes(choice.rule)}
								onCheckedChange={(on) => toggle(choice.rule, on)}
								disabled={locked}
							/>
							<Field.Label for={`notify-${choice.rule}`}>{choice.label}</Field.Label>
						</Field.Field>
					{/each}
				</Field.Group>
			</Field.Set>

			<p class="text-sm text-muted-foreground">
				<code translate="no">platform-sentinel</code> reads this while it runs, so a save takes effect within half
				a minute, with no restart. It watches the whole journal, not only this platform’s units.
			</p>

			{#if refused}
				<Alert.Root variant="destructive" aria-live="polite">
					<CircleAlertIcon />
					<Alert.Title>The rules were not saved</Alert.Title>
					<Alert.Description>{refused}</Alert.Description>
				</Alert.Root>
			{/if}

			{#if current.controls}
				<Button type="submit" class="self-start" disabled={saving}>
					{saving ? "Saving…" : "Save rules"}
				</Button>
			{:else}
				<p class="text-sm text-muted-foreground">
					Read-only. Open through the tailnet to change this.
				</p>
			{/if}
		</form>
	{/if}
</div>
