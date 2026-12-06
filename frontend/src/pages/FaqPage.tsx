import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ChevronDown } from 'lucide-react';
import { useAuth } from '../lib/auth';
import { ROLE_HOME } from '../lib/types';
import { Card, PageHeader } from '../components/ui';

interface Faq {
  q: string;
  a: string;
}

const SECTIONS: { title: string; items: Faq[] }[] = [
  {
    title: 'Wallet and top-up',
    items: [
      {
        q: 'Is my money safe in the TapRide wallet?',
        a: 'Every balance change is written to a ledger that cannot be edited. Top-ups go through Stripe, so TapRide never sees or stores your card number. Your NIC, mobile number and email are stored encrypted.',
      },
      {
        q: 'Why is part of my balance shown as "held"?',
        a: 'When you board, the highest fare on the route is held from your wallet. The held money is still yours. When you get off, only the fare for the stages you travelled is charged and the rest goes back to your available balance.',
      },
      {
        q: 'My top-up was paid but the balance did not change.',
        a: 'The wallet is credited only after Stripe confirms the payment. Refresh the wallet page after a minute. If it still has not arrived, contact support with the time of the payment.',
      },
    ],
  },
  {
    title: 'Travelling',
    items: [
      {
        q: 'How do I pay for a bus ride?',
        a: 'Scan the Entry QR shown by the conductor when you get on, and the Exit QR when you get off. The fare is calculated from the stage where you boarded and the stage where you got off.',
      },
      {
        q: 'What if my phone cannot scan the QR?',
        a: 'Show your wallet QR to the conductor, or give your NIC and pass key. The conductor can also scan the printed QR on the bus or issue a cash ticket.',
      },
      {
        q: 'What happens if I forget to scan when I get off?',
        a: 'The journey stays open. After the time limit set by the administrator it becomes an exception, and an administrator charges the correct fare or releases the hold. You are never charged automatically for a missed exit.',
      },
    ],
  },
  {
    title: 'Internet connection',
    items: [
      {
        q: 'Does TapRide work offline?',
        a: 'No. TapRide is online-only. When your device is offline the app shows a banner and refuses scans and top-ups with the message "nothing was saved". Nothing is stored on your phone to be sent later.',
      },
    ],
  },
  {
    title: 'Disputes and receipts',
    items: [
      {
        q: 'I think I was charged the wrong fare.',
        a: 'Open the journey in your history and choose "Dispute fare". Explain what happened. An administrator reviews it and, if you are right, refunds the difference to your wallet.',
      },
      {
        q: 'Where can I find my receipt?',
        a: 'Every completed journey has a digital receipt. Open the journey from your history to view or print it.',
      },
    ],
  },
  {
    title: 'Bus owners and crew',
    items: [
      {
        q: 'How does a bus owner join TapRide?',
        a: 'Register as an operator. An administrator checks and approves your business and each bus before they can be used.',
      },
      {
        q: 'I am a conductor and forgot my password.',
        a: 'Ask your bus owner to reset it. You will get a temporary password that must be changed when you sign in.',
      },
    ],
  },
];

function Question({ item }: { item: Faq }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="border-b border-[#e4eaf3] last:border-0">
      <button
        type="button"
        className="flex w-full items-center justify-between gap-3 py-3 text-left font-bold"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        title={open ? 'Hide answer' : 'Show answer'}
      >
        {item.q}
        <ChevronDown className={`h-4 w-4 shrink-0 transition ${open ? 'rotate-180' : ''}`} aria-hidden />
      </button>
      {open && <p className="pb-4 text-sm leading-6 text-[#4d5b74]">{item.a}</p>}
    </div>
  );
}

/** Help page (SRS 4.1.10): common questions for every role. */
export default function FaqPage() {
  const { user } = useAuth();
  return (
    <div className="min-h-screen bg-[#f5f8fd]">
      <header className="border-b border-[#e4eaf3] bg-white">
        <div className="mx-auto flex h-14 max-w-3xl items-center justify-between px-4">
          <Link to="/" className="flex items-center gap-2 font-['Manrope',sans-serif] text-lg font-extrabold">
            <img src="/logo.jpeg" alt="" className="h-7 w-7 rounded-lg" /> TapRide
          </Link>
          <Link to={user ? ROLE_HOME[user.role] : '/login'} className="text-sm font-bold text-[#2156e8]">
            {user ? 'My dashboard' : 'Sign in'}
          </Link>
        </div>
      </header>
      <main className="mx-auto max-w-3xl space-y-4 px-4 py-6">
        <PageHeader title="Help & FAQ" subtitle="Answers to common questions about the wallet, travelling and your account." />
        {SECTIONS.map((section) => (
          <Card key={section.title} title={section.title}>
            {section.items.map((item) => (
              <Question key={item.q} item={item} />
            ))}
          </Card>
        ))}
        <p className="text-center text-sm text-[#6e7a91]">
          Fares for each route are listed on the{' '}
          <Link className="font-bold text-[#2156e8]" to="/routes">
            Routes & fares
          </Link>{' '}
          page.
        </p>
      </main>
    </div>
  );
}
