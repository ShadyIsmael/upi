export type AccountKind = "asset" | "liability" | "equity";

export interface Account {
  id: string;
  kind: AccountKind;
  currency: string;
}

export function isDebitNormal(account: Account): boolean {
  return account.kind === "asset";
}
