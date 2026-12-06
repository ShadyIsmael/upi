import { LedgerEntry } from "../domain/entry";

export class LedgerRepository {
  private entries: LedgerEntry[] = [];
  private sequence = 0;

  nextEntryId(): string {
    this.sequence += 1;
    return `le-${String(this.sequence).padStart(6, "0")}`;
  }

  insert(entry: LedgerEntry): LedgerEntry {
    this.entries.push(entry);
    return entry;
  }

  findByRequestKey(key: string): LedgerEntry | undefined {
    return this.entries.find((entry) => entry.requestKey === key);
  }

  all(): readonly LedgerEntry[] {
    return this.entries;
  }
}
