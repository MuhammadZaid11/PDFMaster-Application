import type { FeaturePreview } from '../types/api';

interface FeatureCardProps {
  feature: FeaturePreview;
}

export function FeatureCard({ feature }: FeatureCardProps) {
  return (
    <article className="feature-card">
      <div className="feature-card__header">
        <span className={`tier-pill tier-pill--${feature.tier.toLowerCase()}`}>
          {feature.tierLabel}
        </span>
      </div>
      <h3 className="feature-card__title">{feature.title}</h3>
      <p className="feature-card__desc">{feature.description}</p>
    </article>
  );
}
