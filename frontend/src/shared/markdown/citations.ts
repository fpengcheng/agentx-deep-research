export function escapeCustomCitationTokens(markdown: string) {
  return markdown.replace(
    /\[\[cite:([^\]\n]+)\]\]/g,
    (_match, citationId: string) => `\\[\\[cite:${citationId}\\]\\]`,
  );
}
