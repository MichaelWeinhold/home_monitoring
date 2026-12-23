export const RETRY_MILLISECONDS = 500;

export type Message = { data: string; id: string };

export function listen(
	address: () => string,
	name: string,
	received: (message: Message) => void,
	opened?: () => void,
): () => void {
	let source: EventSource | null = null;
	let pending: ReturnType<typeof setTimeout> | null = null;
	let closed = false;

	function open(): void {
		const current = new EventSource(address());
		source = current;
		current.addEventListener(name, (event) => {
			if (event instanceof MessageEvent && typeof event.data === "string") {
				received({ data: event.data, id: event.lastEventId });
			}
		});
		current.addEventListener("open", () => opened?.());
		current.addEventListener("error", () => {
			if (closed || current.readyState !== EventSource.CLOSED) return;
			pending = setTimeout(open, RETRY_MILLISECONDS);
		});
	}

	open();
	return () => {
		closed = true;
		if (pending !== null) clearTimeout(pending);
		source?.close();
	};
}
