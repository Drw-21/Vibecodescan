import Link from "next/link";
import { EmptyState } from "@/components/ui/feedback";

export default function NotFound() {
  return (
    <main className="mx-auto max-w-lg pt-24">
      <EmptyState title="Page not found">
        <Link href="/" className="text-brand underline">
          Go to the start page
        </Link>
      </EmptyState>
    </main>
  );
}
