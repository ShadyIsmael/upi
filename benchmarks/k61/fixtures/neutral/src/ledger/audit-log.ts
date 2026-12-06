import { config } from "../config";
import { LedgerEntry } from "../domain/entry";

export interface AuditRecord {
  ref: string;
  entryId: string;
  accountId: string;
  amount: number;
  direction: string;
  recordedAt: string;
}

export class AuditLog {
  private records: AuditRecord[] = [];

  record(entry: LedgerEntry): AuditRecord {
    const record: AuditRecord = {
      ref: `${config.auditPrefix}-${entry.entryId}`,
      entryId: entry.entryId,
      accountId: entry.accountId,
      amount: entry.amount,
      direction: entry.direction,
      recordedAt: new Date().toISOString(),
    };
    this.records.push(record);
    return record;
  }

  all(): readonly AuditRecord[] {
    return this.records;
  }
}
