import "server-only";

import { cache } from "react";

import { getOperator, type OperatorView } from "./ops";

/**
 * Who the operator key belongs to, asked once per request: the layout (sidebar) and the page
 * both need it, and React's `cache` lets them share one call to `/ops/me`.
 */
export const currentOperator = cache((): Promise<OperatorView> => getOperator());
