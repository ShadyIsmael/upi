export interface LedgerConfig {
  maxAmount: number;
  auditPrefix: string;
}

export const config: LedgerConfig = {
  maxAmount: 1_000_000,
  auditPrefix: "LEDGER",
};
