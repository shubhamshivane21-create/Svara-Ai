type BrandProps = {
  href?: string;
};

export default function Brand({ href = "/" }: BrandProps) {
  return (
    <a className="brand" href={href} aria-label="SVARA AI home">
      <img src="/svara-mark.svg" alt="" width="38" height="38" />
      <span>
        <strong>SVARA <i>AI</i></strong>
        <small>VOICE RECEPTIONIST</small>
      </span>
    </a>
  );
}
