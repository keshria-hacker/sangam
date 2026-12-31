// Keep punctuation in model IDs (e.g. 3.5 vs 35) and marks in Indic scripts.
// Generated from scripts/frontend/catalog_search.ts. See scripts/frontend/README.md.
function fold(value) {
    return value.normalize('NFKC').toLowerCase().replace(/\s+/g, ' ').trim();
}
/** Index a single snapshot. Replacing the snapshot releases all of its rows. */
export function catalogSearch(items, describe, preferTitles = false) {
    const rows = items.map(item => {
        const fields = describe(item);
        return { item, title: fold(fields[0]), text: fold(fields.join(' ')) };
    });
    return (query, include) => {
        const terms = fold(query).split(' ');
        const named = [];
        const matches = [];
        for (const { item, title, text } of rows) {
            if (include && !include(item))
                continue;
            if (preferTitles && terms.every(term => title.includes(term)))
                named.push(item);
            else if (!named.length && terms.every(term => text.includes(term)))
                matches.push(item);
        }
        return named.length ? named : matches;
    };
}
