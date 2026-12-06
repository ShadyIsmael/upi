export type Direction = "debit" | "credit";

export interface LedgerEntry {
  entryId: string;
  accountId: string;
  direction: Direction;
  amount: number;
  currency: string;
  requestKey: string;
  createdAt: string;
}
