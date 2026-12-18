interface PageHeaderProps {
  title: string;
  description?: string;
}

export function PageHeader({ title, description }: PageHeaderProps) {
  return (
    <header className="mb-8 border-b border-stone-200 pb-5">
      <h1 className="font-serif text-3xl text-stone-900">{title}</h1>
      {description ? <p className="mt-2 max-w-2xl text-sm text-stone-600">{description}</p> : null}
    </header>
  );
}
