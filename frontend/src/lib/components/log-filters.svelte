<script lang="ts">
	import ArrowDownWideNarrowIcon from "@lucide/svelte/icons/arrow-down-wide-narrow";
	import ArrowUpNarrowWideIcon from "@lucide/svelte/icons/arrow-up-narrow-wide";
	import * as Select from "#lib/components/ui/select/index.js";
	import { Button } from "#lib/components/ui/button/index.js";
	import { Input } from "#lib/components/ui/input/index.js";
	import { Label } from "#lib/components/ui/label/index.js";
	import { INCLUDES, type Chosen, type Include } from "#lib/filter.js";
	import { LEVELS, short } from "#lib/format.js";

	const ALL = "all";
	const SEARCH = 64;

	let {
		choice,
		units,
		apply,
	}: { choice: Chosen; units: string[]; apply: (next: Chosen) => void } = $props();

	let picked = $state<string[]>([]);
	const today = new Date().toLocaleDateString("sv-SE");

	$effect.pre(() => {
		picked = [...choice.unit];
	});

	const unitLabel = $derived(
		choice.unit.length === 0
			? "All units"
			: choice.unit.length === 1
				? short(choice.unit[0] ?? "")
				: `${choice.unit.length} units`,
	);

	const includeLabel = $derived(
		INCLUDES.find((item) => item.value === choice.include)?.label ?? "",
	);

	function change(update: Partial<Chosen>): void {
		apply({ ...choice, ...update });
	}

	function closed(open: boolean): void {
		const same =
			picked.length === choice.unit.length && picked.every((unit) => choice.unit.includes(unit));
		if (!open && !same) change({ unit: units.filter((unit) => picked.includes(unit)) });
	}

	function field(name: "first" | "last" | "start" | "end" | "search") {
		return (event: Event & { currentTarget: HTMLInputElement }) => {
			change({ [name]: event.currentTarget.value.trim() });
		};
	}

	function isInclude(value: string): value is Include {
		return INCLUDES.some((item) => item.value === value);
	}
</script>

<form
	class="flex flex-wrap items-end gap-2"
	aria-label="Filter the log"
	onsubmit={(event) => event.preventDefault()}
>
	<div class="flex flex-col gap-1">
		<Label for="log-units" class="text-xs text-muted-foreground">Units</Label>
		<Select.Root type="multiple" bind:value={picked} onOpenChange={closed}>
			<Select.Trigger id="log-units" size="sm" class="min-w-32">{unitLabel}</Select.Trigger>
			<Select.Content>
				<Select.Group>
					{#each units as unit (unit)}
						<Select.Item value={unit} label={short(unit)}>{short(unit)}</Select.Item>
					{/each}
				</Select.Group>
			</Select.Content>
		</Select.Root>
	</div>

	<div class="flex flex-col gap-1">
		<Label for="log-level" class="text-xs text-muted-foreground">Level</Label>
		<Select.Root
			type="single"
			value={choice.level || ALL}
			onValueChange={(value) => change({ level: value === ALL ? "" : value })}
		>
			<Select.Trigger id="log-level" size="sm" class="min-w-28">
				{choice.level || "All levels"}
			</Select.Trigger>
			<Select.Content>
				<Select.Group>
					<Select.Item value={ALL} label="All levels">All levels</Select.Item>
					{#each LEVELS as level (level)}
						<Select.Item value={level} label={level}>{level}</Select.Item>
					{/each}
				</Select.Group>
			</Select.Content>
		</Select.Root>
	</div>

	{#if choice.level}
		<div class="flex flex-col gap-1">
			<Label for="log-include" class="text-xs text-muted-foreground">Severity</Label>
			<Select.Root
				type="single"
				value={choice.include}
				onValueChange={(value) => isInclude(value) && change({ include: value })}
			>
				<Select.Trigger id="log-include" size="sm" class="min-w-36">{includeLabel}</Select.Trigger>
				<Select.Content>
					<Select.Group>
						{#each INCLUDES as item (item.value)}
							<Select.Item value={item.value} label={item.label}>{item.label}</Select.Item>
						{/each}
					</Select.Group>
				</Select.Content>
			</Select.Root>
		</div>
	{/if}

	<div class="flex flex-col gap-1">
		<Label for="log-first" class="text-xs text-muted-foreground">First day</Label>
		<Input
			id="log-first"
			type="date"
			autocomplete="off"
			name="first"
			class="h-8 w-auto"
			max={today}
			value={choice.first}
			onchange={field("first")}
		/>
	</div>
	<div class="flex flex-col gap-1">
		<Label for="log-last" class="text-xs text-muted-foreground">Last day</Label>
		<Input
			id="log-last"
			type="date"
			autocomplete="off"
			name="last"
			class="h-8 w-auto"
			max={today}
			value={choice.last}
			onchange={field("last")}
		/>
	</div>
	<div class="flex flex-col gap-1">
		<Label for="log-start" class="text-xs text-muted-foreground">From</Label>
		<Input
			id="log-start"
			type="time"
			autocomplete="off"
			name="start"
			class="h-8 w-auto"
			value={choice.start}
			onchange={field("start")}
		/>
	</div>
	<div class="flex flex-col gap-1">
		<Label for="log-end" class="text-xs text-muted-foreground">To</Label>
		<Input
			id="log-end"
			type="time"
			autocomplete="off"
			name="end"
			class="h-8 w-auto"
			value={choice.end}
			onchange={field("end")}
		/>
	</div>

	<div class="flex min-w-40 flex-1 flex-col gap-1">
		<Label for="log-search" class="text-xs text-muted-foreground">Search</Label>
		<Input
			id="log-search"
			type="search"
			name="search"
			class="h-8"
			maxlength={SEARCH}
			autocomplete="off"
			spellcheck={false}
			placeholder="Words in a message…"
			value={choice.search}
			onchange={field("search")}
		/>
	</div>

	<Button
		variant="outline"
		size="sm"
		onclick={() => change({ newest: !choice.newest })}
	>
		{#if choice.newest}
			<ArrowDownWideNarrowIcon data-icon="inline-start" />
			Newest first
		{:else}
			<ArrowUpNarrowWideIcon data-icon="inline-start" />
			Oldest first
		{/if}
	</Button>
</form>
