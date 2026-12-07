/**
 * Put Movies & Shows sections in the backend's `order` (the user's saved
 * category order). Sections the order doesn't mention keep their default
 * relative position after the ordered ones; with no order, the default
 * order is returned unchanged.
 */
export function orderSections<T extends { key: string }>(
	sections: readonly T[],
	order?: readonly string[] | null,
): T[] {
	if (!order?.length) return [...sections];
	const rank = new Map(order.map((key, index) => [key, index]));
	return [...sections].sort((a, b) => (rank.get(a.key) ?? order.length) - (rank.get(b.key) ?? order.length));
}
