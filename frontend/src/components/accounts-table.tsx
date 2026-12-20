import { Money } from "@/components/money";
import { Problem } from "@/components/problem";
import { apiGet } from "@/lib/api";
import { trialBalance, type Line } from "@/lib/trial-balance";
import type { Account } from "@/lib/types";

const CELL = "py-3 pl-3 text-right";
const HEAD = "py-2 pl-3 text-right font-normal";

type TotalProps = { label: string; amounts: number[]; currency: string; className: string };

function Amount({ amount, currency }: { amount: number | null; currency: string }) {
  return amount === null ? null : (
    <Money amountMinor={amount} currency={currency} column="always" />
  );
}

// Phones have room for one money column: only the side holding the balance is shown,
// with its name under the figure.
function SideCell({ line, side }: { line: Line; side: "debit" | "credit" }) {
  const amount = line[side];
  if (amount === null) return <td className={`${CELL} max-sm:hidden`} />;
  return (
    <td className={CELL}>
      <Amount amount={amount} currency={line.currency} />
      <span className="block text-xs text-muted capitalize sm:hidden">{side}</span>
    </td>
  );
}

function Row({ line }: { line: Line }) {
  return (
    <tr className="border-b border-border align-top">
      <th scope="row" className="py-3 text-left font-normal">
        <span className="block font-medium">{line.name}</span>
        <span className="block text-muted">{line.meaning}</span>
      </th>
      <SideCell line={line} side="debit" />
      <SideCell line={line} side="credit" />
    </tr>
  );
}

function TotalRow({ label, amounts, currency, className }: TotalProps) {
  return (
    <tr className={`font-semibold ${className}`}>
      <th scope="row" className="py-3 text-left">
        {label}
      </th>
      {amounts.map((amount, index) => (
        <td key={index} className={CELL}>
          <Amount amount={amount} currency={currency} />
        </td>
      ))}
    </tr>
  );
}

export async function AccountsTable() {
  const result = await apiGet<Account[]>("/accounts");
  if (!result.ok) return <Problem>{result.problem}</Problem>;
  if (result.data.length === 0) return <p className="text-muted">The ledger has no accounts.</p>;

  const { lines, currency, debitTotal, creditTotal } = trialBalance(result.data);
  return (
    <>
      <table className="w-full border-collapse text-sm">
        <caption className="sr-only">Every account&apos;s balance as a debit or a credit</caption>
        <thead>
          <tr className="border-b border-border text-muted">
            <th scope="col" className="py-2 text-left font-normal">
              Account
            </th>
            <th scope="col" className={`${HEAD} sm:hidden`}>
              Balance
            </th>
            <th scope="col" className={`${HEAD} max-sm:hidden`}>
              Debit
            </th>
            <th scope="col" className={`${HEAD} max-sm:hidden`}>
              Credit
            </th>
          </tr>
        </thead>
        <tbody>
          {lines.map((line) => (
            <Row key={line.id} line={line} />
          ))}
        </tbody>
        <tfoot>
          <TotalRow
            label="Total"
            amounts={[debitTotal, creditTotal]}
            currency={currency}
            className="max-sm:hidden"
          />
          <TotalRow
            label="Total debits"
            amounts={[debitTotal]}
            currency={currency}
            className="sm:hidden"
          />
          <TotalRow
            label="Total credits"
            amounts={[creditTotal]}
            currency={currency}
            className="sm:hidden"
          />
        </tfoot>
      </table>

      <div className="mt-3 text-sm">
        {debitTotal === creditTotal ? (
          <p className="text-success">Debits and credits match.</p>
        ) : (
          <Problem>
            The books are off by{" "}
            <Money amountMinor={Math.abs(debitTotal - creditTotal)} currency={currency} />. Check
            the ledger before trusting these figures.
          </Problem>
        )}
      </div>
    </>
  );
}
