<script lang="ts">
	import {
		decoded,
		fetched,
		isDone,
		isStatus,
		posted,
		Refused,
		type BusState,
		type Service,
		type Status,
		type UnitRow,
		type Verb,
	} from "#lib/api.js";
	import { ago, count, duration, moment, plural, short } from "#lib/format.js";
	import { listen } from "#lib/stream.js";
	import * as AlertDialog from "#lib/components/ui/alert-dialog/index.js";
	import * as Alert from "#lib/components/ui/alert/index.js";
	import * as Card from "#lib/components/ui/card/index.js";
	import * as Table from "#lib/components/ui/table/index.js";
	import { Badge, type BadgeVariant } from "#lib/components/ui/badge/index.js";
	import { Button } from "#lib/components/ui/button/index.js";
	import { Skeleton } from "#lib/components/ui/skeleton/index.js";
	import { toast } from "svelte-sonner";
	import CircleAlertIcon from "@lucide/svelte/icons/circle-alert";

	type Asked = { unit: string; verb: Verb };

	const MINUTE = 60_000;
	const STATES: BusState[] = ["online", "degraded", "offline"];
	const TONE: Record<BusState, BadgeVariant> = {
		online: "secondary",
		degraded: "outline",
		offline: "destructive",
	};

	let status = $state.raw<Status | null>(null);
	let problem = $state<string | null>(null);
	let now = $state(Date.now());
	let asked = $state<Asked | null>(null);
	let busy = $state<string | null>(null);

	const tally = $derived(
		STATES.map((state) => ({
			state,
			total: status?.services.filter((service) => service.state === state).length ?? 0,
		})),
	);

	const byService = $derived(
		new Map((status?.units ?? []).flatMap((row) => (row.service ? [[row.service, row]] : []))),
	);

	$effect(() => {
		const controller = new AbortController();
		fetched("/api/status", isStatus, controller.signal)
			.then((found) => {
				status = found;
				problem = null;
			})
			.catch((error: unknown) => {
				if (!controller.signal.aborted) problem = reason(error);
			});
		const stop = listen(
			() => "/api/status/stream",
			"status",
			({ data }) => {
				const next = decoded(data, isStatus);
				if (next) status = next;
			},
		);
		const ticking = setInterval(() => (now = Date.now()), MINUTE);
		return () => {
			controller.abort();
			stop();
			clearInterval(ticking);
		};
	});

	function reason(error: unknown): string {
		return error instanceof Error ? error.message : "The request failed.";
	}

	function systemd(row: UnitRow | undefined): string {
		if (!row || row.load === null) return "not read";
		if (row.load !== "loaded") return row.load;
		const restarts = row.restarts ? `, ${plural(row.restarts, "restart", "restarts")}` : "";
		return `${row.active} (${row.sub})${restarts}`;
	}

	function bus(row: UnitRow): string {
		if (row.service === null) return "not on the bus";
		return row.bus ?? "absent";
	}

	function reported(service: Service): string {
		if (service.at === null) return "time unknown";
		return service.state === "online" ? `since ${moment(service.at)}` : ago(service.at, now);
	}

	async function perform(unit: string, verb: Verb): Promise<void> {
		busy = unit;
		const id = toast.loading(`Running ${verb} on ${short(unit)}…`);
		try {
			const done = await posted("/api/units", { unit, verb }, isDone);
			toast.success(`${short(unit)}: ${verb} ${done.result}`, { id, description: done.state });
		} catch (error) {
			const acted = error instanceof Refused && error.acted;
			toast.error(reason(error), {
				id,
				description: acted ? "The command ran; its outcome is above." : undefined,
			});
		} finally {
			busy = null;
		}
	}

	function choose(unit: string, verb: Verb): void {
		if (verb === "start") {
			void perform(unit, verb);
			return;
		}
		asked = { unit, verb };
	}

	function confirm(): void {
		if (asked) void perform(asked.unit, asked.verb);
		asked = null;
	}
</script>

<div class="flex flex-col gap-8 p-4 md:p-6">
	<h1 class="text-2xl font-semibold text-balance">Dashboard</h1>

	{#if problem}
		<Alert.Root variant="destructive">
			<CircleAlertIcon />
			<Alert.Title>The status could not be read</Alert.Title>
			<Alert.Description>{problem} Reload the page to try again.</Alert.Description>
		</Alert.Root>
	{/if}

	{#if status === null}
		{#if !problem}
			<div class="grid gap-3 sm:grid-cols-3" aria-hidden="true">
				<Skeleton class="h-20" />
				<Skeleton class="h-20" />
				<Skeleton class="h-20" />
			</div>
		{/if}
	{:else}
		{#if status.unreachable}
			<Alert.Root>
				<CircleAlertIcon />
				<Alert.Title>The bus is not available, so these states may be stale</Alert.Title>
				<Alert.Description>{status.unreachable}</Alert.Description>
			</Alert.Root>
		{/if}

		<dl class="grid grid-cols-3 gap-3">
			{#each tally as { state, total } (state)}
				<Card.Root size="sm">
					<Card.Content class="flex flex-col gap-1">
						<dt class="text-sm text-muted-foreground capitalize">{state}</dt>
						<dd class="text-2xl font-semibold tabular-nums">{count(total)}</dd>
					</Card.Content>
				</Card.Root>
			{/each}
		</dl>

		<section aria-labelledby="services-heading" class="flex flex-col gap-3">
			<h2 id="services-heading" class="text-lg font-semibold">Services</h2>
			{#if status.services.length === 0}
				<p class="text-sm text-muted-foreground">No service has reported its status yet.</p>
			{:else}
				<ul class="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
					{#each status.services as service (service.name)}
						{const row = $derived(byService.get(service.name))}
						<li class="contents">
							<Card.Root size="sm" class="min-w-0">
								<Card.Header>
									<Card.Title class="truncate" translate="no">{service.name}</Card.Title>
									<Card.Description>{reported(service)}</Card.Description>
								</Card.Header>
								<Card.Content class="flex flex-col gap-3">
									<dl class="grid grid-cols-[auto_1fr] items-center gap-x-4 gap-y-1">
										<dt class="text-muted-foreground">systemd</dt>
										<dd class="min-w-0 truncate">{systemd(row)}</dd>
										<dt class="text-muted-foreground">Bus</dt>
										<dd><Badge variant={TONE[service.state]}>{service.state}</Badge></dd>
									</dl>
									{#if service.detail}
										<p class="rounded-md bg-muted px-3 py-2 text-xs break-words text-muted-foreground">
											{service.detail}
										</p>
									{/if}
								</Card.Content>
							</Card.Root>
						</li>
					{/each}
				</ul>
			{/if}
		</section>

		{#if status.units.length > 0}
			<section aria-labelledby="units-heading" class="flex flex-col gap-3">
				<h2 id="units-heading" class="text-lg font-semibold">Units</h2>
				{#if status.unread}
					<Alert.Root>
						<CircleAlertIcon />
						<Alert.Title>systemd was not read, so no unit shows a state</Alert.Title>
						<Alert.Description>{status.unread}</Alert.Description>
					</Alert.Root>
				{/if}
				<Table.Root>
					<Table.Header>
						<Table.Row>
							<Table.Head scope="col">Unit</Table.Head>
							<Table.Head scope="col">systemd</Table.Head>
							<Table.Head scope="col">Bus</Table.Head>
							<Table.Head scope="col">Up</Table.Head>
							<Table.Head scope="col">Reads as</Table.Head>
							{#if status.controls}
								<Table.Head scope="col">Control</Table.Head>
							{/if}
						</Table.Row>
					</Table.Header>
					<Table.Body>
						{#each status.units as row (row.name)}
							<Table.Row data-attention={row.attention || undefined}>
								<Table.Head scope="row" class="h-auto py-2 align-top font-normal">
									<span class="font-medium" translate="no">{row.name}</span>
									{#if row.credentials.length > 0}
										<details class="mt-1 text-xs text-muted-foreground">
											<summary class="cursor-pointer">
												{plural(row.credentials.length, "credential", "credentials")}
											</summary>
											<ul class="mt-1 flex flex-col gap-0.5" translate="no">
												{#each row.credentials as credential (credential.name)}
													<li>
														<code class="text-foreground">{credential.name}</code>
														in <code>{credential.store}</code>, {credential.shared
															? "shared"
															: "own"}, {credential.required ? "required" : "optional"}
													</li>
												{/each}
											</ul>
										</details>
									{/if}
								</Table.Head>
								<Table.Cell class="align-top">{systemd(row)}</Table.Cell>
								<Table.Cell class="align-top">{bus(row)}</Table.Cell>
								<Table.Cell class="align-top tabular-nums">
									{row.uptime_seconds === null ? "—" : duration(row.uptime_seconds)}
								</Table.Cell>
								<Table.Cell class={["align-top", row.attention && "font-medium text-destructive"]}>
									{row.reading}
								</Table.Cell>
								{#if status.controls}
									<Table.Cell class="align-top">
										{#if row.load !== null}
											<div class="flex gap-2">
												{#each row.verbs as verb (verb)}
													<Button
														variant={verb === "stop" ? "destructive" : "outline"}
														size="sm"
														disabled={busy === row.name}
														onclick={() => choose(row.name, verb)}
														aria-label={`${verb} ${row.name}`}
													>
														{verb}
													</Button>
												{/each}
											</div>
										{/if}
									</Table.Cell>
								{/if}
							</Table.Row>
						{/each}
					</Table.Body>
				</Table.Root>
			</section>
		{/if}
	{/if}
</div>

<AlertDialog.Root open={asked !== null} onOpenChange={(open) => !open && (asked = null)}>
	<AlertDialog.Content>
		<AlertDialog.Header>
			<AlertDialog.Title>
				{asked ? `${asked.verb === "stop" ? "Stop" : "Restart"} ${short(asked.unit)}?` : ""}
			</AlertDialog.Title>
			<AlertDialog.Description>
				{asked?.verb === "stop"
					? "The unit stays down until someone starts it again or the Pi reboots."
					: "The unit goes down for a moment and its open connections drop."}
			</AlertDialog.Description>
		</AlertDialog.Header>
		<AlertDialog.Footer>
			<AlertDialog.Cancel>Cancel</AlertDialog.Cancel>
			<AlertDialog.Action
				variant={asked?.verb === "stop" ? "destructive" : "default"}
				onclick={confirm}
			>
				{asked?.verb === "stop" ? "Stop unit" : "Restart unit"}
			</AlertDialog.Action>
		</AlertDialog.Footer>
	</AlertDialog.Content>
</AlertDialog.Root>
