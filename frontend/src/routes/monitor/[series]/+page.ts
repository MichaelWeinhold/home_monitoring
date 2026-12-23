import { error } from "@sveltejs/kit";
import { SERIES, type Series } from "#lib/api.js";
import type { EntryGenerator, PageLoad } from "./$types";

export const entries: EntryGenerator = () =>
  SERIES.map((series) => ({ series }));

function known(value: string): value is Series {
  const allowed: readonly string[] = SERIES;
  return allowed.includes(value);
}

export const load: PageLoad = ({ params }) => {
  if (!known(params.series)) error(404, "No such series");
  return { series: params.series };
};
