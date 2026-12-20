# Credo dashboard: design direction

Written before any component (spec section 20). Change this file first, then the code.

## Who it is for

The **platform operator**, checking one thing: did the money go where it should? So the
screens show the ledger, the fees and the margin, not sales charts.

## The one memorable thing: the books, visibly balancing

The overview does not open with a row of stat cards. It opens with the equation the ledger
guarantees, filled with live balances:

    $14.26      =      $14.12        +      $0.88       −      $0.74
    Cash held          Owed to              Platform           Stripe fees
                       merchants            fees

If the two sides ever differ, the line turns into an error that says so.

A payment's page shows the same money from one payment's side, as a bar that adds up to the
amount paid: merchant, Stripe, and what the platform keeps. If Stripe took more than the
platform fee (an international card can), the page says the platform lost money on it.

Everything around these two stays quiet.

## Screens

| Screen | Shows | API |
|---|---|---|
| Overview | the equation, the newest payments | `GET /accounts`, `GET /payments` |
| Payments | list, filter by status, older pages | `GET /payments` |
| Payment | amount, status, split bar, ledger | `GET /payments/{id}`, `…/ledger` |
| Accounts | every account on its debit or credit side, with totals (a trial balance) | `GET /accounts` |
| New test payment | a Stripe test card payment, then each step it passes through | `POST /payments`, then `GET /payments/{id}` and `…/ledger` |

## Layout

Laptop: a narrow side navigation, content left-aligned, amounts right-aligned.

    Credo      |  $14.26  =  $14.12  +  $0.88  −  $0.74
    Overview   |
    Payments   |  Newest payments
    Accounts   |  succeeded    12:04                  $15.00
    New test   |  failed       11:58                   $8.00

Phone: navigation moves to a bottom bar, the equation reads downwards like a receipt, table
rows become stacked rows, and the ledger's two columns stack (debits, then credits).

The ledger is laid out as accountants write it, one such table per transaction:

    Debit                        Credit
    System Cash     $15.00       Demo Merchant    $14.12
                                 Platform Fees     $0.88
    Total           $15.00       Total            $15.00

## Colour

From the harmonies of `#DF04FF`; greys are tinted with the same hue. Body text is at least
4.5:1 on its surface.

| Token | Light | Dark |
|---|---|---|
| background | `#FBF8FB` | `#150E16` |
| surface | `#FFFFFF` | `#201721` |
| border | `#E7DEE8` | `#3B2E3D` |
| text | `#251528` | `#F2EDF3` |
| muted text | `#6D5C70` | `#B1A2B3` |
| primary (buttons, links, focus) | `#9F00B8` | `#EC70FF` |
| success | `#1D7010` | `#77D369` |
| waiting | `#8B5E04` | `#F5CD47` |
| danger (not a harmony: red must read as red) | `#B81E2B` | `#F76E79` |
| bar: platform keeps | `#DF04FF` | `#EC70FF` |
| bar: merchant | `#6004FF` | `#9A66FF` |
| bar: Stripe | `#00A88F` | `#00C9AA` |

`#DF04FF` itself is 3.8:1 on white, so it is for marks and large shapes, never small text.
Status is always written in words; colour only repeats it.

## Type

**Poppins only**, weights 400, 500, 600. Sizes: 12, 14, 16, 20, 25, 31 px. Sentence case.

Poppins digits are not equal width (its "1" is half as wide as the rest), so in amount
columns each digit sits in a box `0.64em` wide. Screen readers get the amount as one string.

## Shape, space, motion

- 4 px spacing steps. Rows are compact: an operator scans many.
- Grouping comes from space and hairlines. Only things you can press or type into get a
  filled, rounded shape (8 px).
- One motion: the split bar fills when a payment opens. Other transitions only answer a tap
  or click, 150 ms. None of it when the system asks for reduced motion.
- Light or dark follows the system setting.

## Words

Name money by whose it is ("Owed to merchants"), never a raw negative balance. A button says
what it does ("Create test payment"). An empty list says what to do next. An error says what
failed and how to fix it.

## How it talks to the API

Next.js (App Router, TypeScript, Tailwind). The server side calls the API with the key from its own
environment, so the key never reaches the browser and the API needs no CORS.

## The test payment

Three steps on one screen: the amount, the card, then what the system did with it. The last one
is a real sequence, so it is a numbered list in the markup and reads top to bottom: Stripe
accepted the payment, webhook received, ledger posted, Stripe's fee booked. Each ticks when the
database says so, and a step that does not arrive says which process to check.

The card form is Stripe's Payment Element with the publishable test key, so the card number
never touches our servers. It is given our colour tokens and Poppins.

## Open before release

- **No login.** Whoever can open the dashboard can see everything and create test payments.
  The dev and start scripts listen on this machine only (127.0.0.1) until it has one.
