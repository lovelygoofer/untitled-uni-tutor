interface EmptyStateProps {
  title: string;
  description: string;
}

/** Shown where content will appear once data exists. */
export function EmptyState({ title, description }: EmptyStateProps) {
  return (
    <div className="rounded-md border border-dashed border-stone-300 px-6 py-10 text-center">
      <p className="text-sm font-medium text-stone-800">{title}</p>
      <p className="mx-auto mt-1 max-w-md text-sm text-stone-500">{description}</p>
    </div>
  );
}
