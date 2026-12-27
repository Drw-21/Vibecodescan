"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Loading, Notice } from "@/components/ui/feedback";
import { Field, Textarea } from "@/components/ui/field";
import { Card, PageHeader } from "@/components/ui/layout";
import { Loaded } from "@/features/insights/query-state";
import { useOnceKey } from "@/hooks/use-once-key";
import { useOrganization, useOrgGet, useOrgWrite } from "@/hooks/use-organization";
import { showServerErrors, useZodForm } from "@/hooks/use-zod-form";
import type { OrgResult } from "@/lib/api";
import { formatDateTime } from "@/lib/dates";
import { formatNumber, isNumber } from "@/lib/money";

type Question = OrgResult<"get", "/analyst/questions">[number];

const EXAMPLES = [
  "Why did sales change this week?",
  "Which products should I reorder?",
  "Which products have not sold in 30 days?",
  "What is my gross profit this month?",
];
const LOOKUPS: Record<string, string> = {
  sales_overview: "Sales overview",
  explain_sales_change: "What changed",
  product_sales: "Product sales",
  trends: "Trends",
  stock_advice: "Stock advice",
  forecasts: "Forecasts",
  unusual_figures: "Unusual figures",
  customer_groups: "Customer groups",
  profit_and_loss: "Profit and loss",
};

export function AnalystScreen() {
  const status = useOrgGet("/analyst/status");
  return (
    <>
      <PageHeader
        title="Ask the analyst"
        description="Ask about your business in your own words. Answers use only figures found in your records."
      />
      <Loaded query={status}>
        {(data) =>
          data.status === "not_configured" ? (
            <Notice title="Not set up yet">
              This needs an account with an outside AI service. Whoever runs the system can add it.
              Everything under Insights works without it.
            </Notice>
          ) : data.status === "switched_off" ? (
            <SwitchedOff />
          ) : (
            <Conversation left={data.questions_left} />
          )
        }
      </Loaded>
    </>
  );
}

function SwitchedOff() {
  const { can } = useOrganization();
  return (
    <Notice title="Switched off">
      <p>
        When it is on, your question and summary figures such as sales, stock and product names are
        sent to an outside AI service, Anthropic, to write the answer. Names of customers, patients
        and staff in your records are not sent.
      </p>
      <p className="mt-2">
        {can("organization.manage")
          ? "You can switch it on under Business and staff, in the Business tab."
          : "The owner can switch it on."}
      </p>
    </Notice>
  );
}

const schema = z.object({
  question: z.string().trim().min(3, "Type a question").max(1000, "Use at most 1,000 characters"),
});

function Conversation({ left }: { left: number }) {
  const cache = useQueryClient();
  const [conversation, setConversation] = useState<string | null>(null);
  const [round, setRound] = useState(0);
  const list = useOrgGet(
    "/analyst/questions",
    {},
    {
      refetchInterval: (query) =>
        query.state.data?.some((item) => item.status === "working") ? 2_000 : false,
    },
  );
  const ask = useOrgWrite("post", "/analyst/questions");
  const key = useOnceKey();
  const form = useZodForm(schema, { question: "" });
  const submit = form.handleSubmit(async ({ question }) => {
    try {
      const asked = await ask.mutateAsync({
        key: `${key}-${round}`,
        body: { question, conversation_id: conversation },
      });
      setConversation(asked.conversation_id);
      setRound(round + 1);
      form.reset();
      await cache.invalidateQueries();
    } catch (error) {
      showServerErrors(form, error);
    }
  });
  const { errors, isSubmitting } = form.formState;
  return (
    <Loaded query={list}>
      {(questions) => {
        const current = questions.filter((item) => item.conversation_id === conversation).reverse();
        const working = current.some((item) => item.status === "working");
        const earlier = questions.filter(
          (item) => item.id === item.conversation_id && item.id !== conversation,
        );
        return (
          <div className="grid gap-5 lg:grid-cols-[1fr_18rem]">
            <div className="space-y-4">
              <div aria-live="polite" className="space-y-4">
                {current.map((item) => (
                  <Answer key={item.id} item={item} />
                ))}
              </div>
              {current.length === 0 && (
                <div className="flex flex-wrap gap-2">
                  {EXAMPLES.map((example) => (
                    <Button
                      key={example}
                      size="sm"
                      variant="secondary"
                      onClick={() => form.setValue("question", example)}
                    >
                      {example}
                    </Button>
                  ))}
                </div>
              )}
              <Card className="p-4">
                <form onSubmit={submit} noValidate className="space-y-3">
                  <Field
                    label="Your question"
                    hint="Do not type names of patients or customers."
                    error={errors.question?.message ?? errors.root?.message}
                  >
                    <Textarea rows={2} {...form.register("question")} />
                  </Field>
                  <div className="flex items-center justify-between gap-3">
                    <Button type="submit" busy={isSubmitting} disabled={working || left === 0}>
                      Ask
                    </Button>
                    <p className="text-sm text-muted">
                      {left === 0 ? "No questions left today" : `${left} questions left today`}
                    </p>
                  </div>
                </form>
              </Card>
              <p className="text-sm text-muted">
                It can only read. It never changes stock, money or accounts. Explanations can be
                wrong, so check the figures behind an answer before acting on it.
              </p>
            </div>
            <aside aria-label="Earlier questions" className="space-y-2">
              {conversation && (
                <Button
                  variant="secondary"
                  className="w-full"
                  onClick={() => setConversation(null)}
                >
                  New conversation
                </Button>
              )}
              {earlier.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className="block w-full truncate rounded-control px-3 py-2 text-left text-sm hover:bg-black/5"
                  onClick={() => setConversation(item.conversation_id)}
                >
                  {item.question}
                </button>
              ))}
            </aside>
          </div>
        );
      }}
    </Loaded>
  );
}

function Answer({ item }: { item: Question }) {
  const { settings } = useOrganization();
  return (
    <Card className="p-5">
      <p className="font-medium">{item.question}</p>
      <p className="text-sm text-muted">{formatDateTime(item.created_at, settings.timezone)}</p>
      {item.status === "working" && <Loading label="Looking at your figures" />}
      {item.status === "failed" && (
        <div className="mt-3">
          <Notice tone="warning" title="No answer">
            {item.problem}
          </Notice>
        </div>
      )}
      {item.answer && (
        // Shown as plain text, so nothing in an answer can act as part of the page.
        <p className="mt-3 max-w-prose whitespace-pre-wrap">{item.answer.replaceAll("**", "")}</p>
      )}
      {item.evidence.length > 0 && (
        <details className="mt-4 text-sm">
          <summary className="cursor-pointer text-muted">Figures behind this answer</summary>
          {item.evidence.map((lookup, index) => (
            <div key={index} className="mt-3">
              <p className="font-medium">{LOOKUPS[String(lookup.tool)] ?? String(lookup.tool)}</p>
              <div
                className="mt-1 max-h-96 overflow-auto rounded-control bg-canvas p-3"
                tabIndex={0}
                role="region"
                aria-label="Figures"
              >
                <Evidence value={lookup.result} />
              </div>
            </div>
          ))}
        </details>
      )}
    </Card>
  );
}

/** Shows whatever a lookup returned as plain lists, so nothing it used is hidden. */
function Evidence({ value }: { value: unknown }) {
  if (value === null || value === undefined) return <>–</>;
  if (Array.isArray(value)) {
    if (value.length === 0) return <>None</>;
    return (
      <ul className="space-y-2">
        {value.map((item, index) => (
          <li key={index} className="border-l-2 border-line pl-3">
            <Evidence value={item} />
          </li>
        ))}
      </ul>
    );
  }
  if (typeof value === "object") {
    return (
      <dl className="space-y-1">
        {Object.entries(value).map(([name, item]) => {
          const isNested = typeof item === "object" && item !== null;
          const label = name.replaceAll("_", " ");
          return (
            <div key={name} className={isNested ? "" : "flex justify-between gap-4"}>
              <dt className="text-muted">{label.charAt(0).toUpperCase() + label.slice(1)}</dt>
              <dd className={isNested ? "mt-1 pl-3" : "text-right tabular-nums"}>
                <Evidence value={item} />
              </dd>
            </div>
          );
        })}
      </dl>
    );
  }
  const text = String(value);
  if (typeof value === "boolean") return <>{value ? "Yes" : "No"}</>;
  return <>{isNumber(text) ? formatNumber(text) : text}</>;
}
