export interface ClipboardWriter {
  writeText(text: string): Promise<void>;
}

export async function copyExcursionLink(
  excursionId: number,
  origin: string,
  clipboard: ClipboardWriter | undefined,
): Promise<void> {
  if (!clipboard) {
    throw new Error("Буфер обмена недоступен");
  }
  await clipboard.writeText(new URL(`/excursions/${excursionId}`, origin).href);
}
