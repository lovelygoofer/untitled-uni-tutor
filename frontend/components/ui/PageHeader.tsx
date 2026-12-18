interface PageHeaderProps {
  title: string;
  description?: string;
}

export function PageHeader({ title, description }: PageHeaderProps) {
  return (
    <header className="mb-8 md:mb-10">
      <h1 className="font-serif text-3xl tracking-tight text-stone-900 md:text-4xl">{title}</h1>
      {description ? (
        <p className="mt-3 max-w-2xl text-[15px] leading-relaxed text-stone-600">{description}</p>
      ) : null}
    </header>
  );
}
