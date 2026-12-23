<script lang="ts">
	import "./layout.css";
	import type { Component } from "svelte";
	import { page } from "$app/state";
	import LayoutDashboardIcon from "@lucide/svelte/icons/layout-dashboard";
	import ScrollTextIcon from "@lucide/svelte/icons/scroll-text";
	import RotateCcwClockIcon from "@lucide/svelte/icons/rotate-ccw-clock";
	import ActivityIcon from "@lucide/svelte/icons/activity";
	import PowerIcon from "@lucide/svelte/icons/power";
	import BellIcon from "@lucide/svelte/icons/bell";
	import * as Sidebar from "#lib/components/ui/sidebar/index.js";
	import { Separator } from "#lib/components/ui/separator/index.js";
	import { Toaster } from "#lib/components/ui/sonner/index.js";

	type Link = { href: string; label: string; icon: Component };

	let { children } = $props();

	const main: Link[] = [
		{ href: "/", label: "Dashboard", icon: LayoutDashboardIcon },
		{ href: "/logs", label: "Logs", icon: ScrollTextIcon },
		{ href: "/boots", label: "Boots", icon: RotateCcwClockIcon },
		{ href: "/monitor", label: "Monitor", icon: ActivityIcon },
	];

	const settings: Link[] = [
		{ href: "/settings/power", label: "Power", icon: PowerIcon },
		{ href: "/settings/notifications", label: "Notifications", icon: BellIcon },
	];

	const titles: Record<string, string> = {
		"/": "Dashboard",
		"/logs": "Logs",
		"/boots": "Boots",
		"/monitor": "Monitor",
		"/settings/power": "Power",
		"/settings/notifications": "Notifications",
	};

	const title = $derived(titles[page.url.pathname] ?? null);

	function active(href: string): boolean {
		const path = page.url.pathname;
		return href === "/" ? path === "/" : path === href || path.startsWith(`${href}/`);
	}
</script>

<svelte:head>
	{#if title}
		<title>{title} · Home platform</title>
	{/if}
</svelte:head>

{#snippet links(items: Link[])}
	<Sidebar.Menu>
		{#each items as item (item.href)}
			<Sidebar.MenuItem>
				<Sidebar.MenuButton
					isActive={active(item.href)}
					class="data-active:bg-sidebar-primary data-active:text-sidebar-primary-foreground data-active:hover:bg-sidebar-primary/85 data-active:hover:text-sidebar-primary-foreground"
				>
					{#snippet child({ props })}
						<a
							href={item.href}
							aria-current={page.url.pathname === item.href ? "page" : undefined}
							{...props}
						>
							<item.icon />
							<span>{item.label}</span>
						</a>
					{/snippet}
				</Sidebar.MenuButton>
			</Sidebar.MenuItem>
		{/each}
	</Sidebar.Menu>
{/snippet}

<a
	href="#content"
	class="sr-only focus-visible:not-sr-only focus-visible:fixed focus-visible:top-2 focus-visible:left-2 focus-visible:z-50 focus-visible:rounded-md focus-visible:bg-background focus-visible:px-3 focus-visible:py-2"
>
	Skip to content
</a>

<Sidebar.Provider>
	<Sidebar.Root>
		<Sidebar.Header>
			<a href="/" class="px-2 py-1.5 text-sm font-semibold">Home platform</a>
		</Sidebar.Header>
		<Sidebar.Content>
			<nav aria-label="Main" class="contents">
				<Sidebar.Group>
					<Sidebar.GroupContent>
						{@render links(main)}
					</Sidebar.GroupContent>
				</Sidebar.Group>
				<Sidebar.Group>
					<Sidebar.GroupLabel>Settings</Sidebar.GroupLabel>
					<Sidebar.GroupContent>
						{@render links(settings)}
					</Sidebar.GroupContent>
				</Sidebar.Group>
			</nav>
		</Sidebar.Content>
	</Sidebar.Root>
	<Sidebar.Inset class="h-svh min-w-0">
		<header class="flex h-12 shrink-0 items-center gap-2 border-b px-4">
			<Sidebar.Trigger aria-label="Toggle navigation" />
			<Separator orientation="vertical" class="h-4" />
			<span class="text-sm text-muted-foreground">Home platform</span>
		</header>
		<main id="content" tabindex="-1" class="flex min-h-0 flex-1 flex-col">
			{@render children()}
		</main>
	</Sidebar.Inset>
</Sidebar.Provider>

<Toaster position="bottom-right" />
