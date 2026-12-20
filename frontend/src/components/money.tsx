import { formatMoney } from "@/lib/money";

const DIGIT = /\d/;

// Poppins digits differ in width. Where amounts sit under one another, each digit
// gets an equal box; elsewhere the font's own spacing looks right.
const BOX = {
  always: "inline-block w-[0.64em] text-center",
  narrow: "max-lg:inline-block max-lg:w-[0.64em] max-lg:text-center",
};

type Props = { amountMinor: number; currency: string; column?: keyof typeof BOX };

export function Money({ amountMinor, currency, column }: Props) {
  const text = formatMoney(amountMinor, currency);
  if (!column) return <span className="whitespace-nowrap">{text}</span>;

  return (
    <span className="whitespace-nowrap">
      {/* Screen readers get one number, not a row of boxes. */}
      <span className="sr-only">{text}</span>
      <span aria-hidden="true">
        {Array.from(text, (char, index) =>
          DIGIT.test(char) ? (
            <span key={index} className={BOX[column]}>
              {char}
            </span>
          ) : (
            char
          ),
        )}
      </span>
    </span>
  );
}
