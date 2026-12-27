import type { Metadata } from "next";
import { InvitationForm } from "@/features/account/invitation-form";

export const metadata: Metadata = { title: "Join a business" };

export default function InvitationPage() {
  return <InvitationForm />;
}
