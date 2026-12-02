import type { components } from "./api-types";

export type S = components["schemas"];

export type Page<T> = { page: number; page_size: number; total: number; items: T[] };
