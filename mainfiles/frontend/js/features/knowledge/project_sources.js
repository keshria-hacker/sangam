export const SOURCE_PRIORITY = [
  ['preferred', 'Preferred'],
  ['normal', 'Normal'],
  ['low', 'Low'],
];

const PRIORITY_ORDER = new Map(SOURCE_PRIORITY.map(([value], order) => [value, order]));

export function orderedProjectSources(items, settingsFor = (item) => item) {
  return [...items].sort((left, right) => {
    const a = settingsFor(left);
    const b = settingsFor(right);
    const rank = (settings) => PRIORITY_ORDER.get(settings?.source_priority) ?? 1;
    return rank(a) - rank(b) || Number(Boolean(b?.source_trusted)) - Number(Boolean(a?.source_trusted));
  });
}
