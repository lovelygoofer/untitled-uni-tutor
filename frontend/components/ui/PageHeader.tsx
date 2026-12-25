interface PageHeaderProps {
  title: string;
  description?: string;
  /** The page's main action, e.g. a button link. */
  action?: React.ReactNode;
}

export function PageHeader({ title, description, action }: PageHeaderProps) {
  return (
    <header className="mb-7 flex flex-wrap items-end justify-between gap-x-8 gap-y-4 border-b border-line pb-5">
      <div className="min-w-0">
        <h1 className="font-serif text-3xl tracking-tight text-ink md:text-title">{title}</h1>
        {description ? <p className="mt-1.5 max-w-2xl text-muted">{description}</p> : null}
      </div>
      {action}
    </header>
  );
}
