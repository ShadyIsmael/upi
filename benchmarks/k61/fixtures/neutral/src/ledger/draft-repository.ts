import { LedgerEntry } from "../domain/entry";

// Legacy draft capture used by an earlier admin console. Not wired into the
// posting path; kept for historical import scripts.
export class DraftRepository {
  private drafts = new Map<string, Partial<LedgerEntry>>();

  saveDraft(key: string, draft: Partial<LedgerEntry>): void {
    this.drafts.set(key, draft);
  }

  getDraft(key: string): Partial<LedgerEntry> | undefined {
    return this.drafts.get(key);
  }
}
