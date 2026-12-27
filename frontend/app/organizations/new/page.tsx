import type { Metadata } from "next";
import AccountLayout from "@/app/(account)/layout";
import { OrganizationForm } from "@/features/account/organization-form";

export const metadata: Metadata = { title: "Set up your business" };

export default function NewOrganizationPage() {
  return (
    <AccountLayout>
      <OrganizationForm />
    </AccountLayout>
  );
}
