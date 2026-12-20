import { RecipeSearch, useRecipeSearch } from '../../components/RecipeSearch';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { listPublicRecipes } from '../../api/client';
import { EmptyState, ErrorState, LoadingState } from '../../components/StateViews';
import type { RecipeSummary } from '../../types/recipe';
import { formatRecipeDate } from '../../utils/formatDate';

function sortNewestPublishedFirst(recipes: RecipeSummary[]): RecipeSummary[] {
  return [...recipes].sort((a, b) =>
    (b.publishedAt ?? b.createdAt).localeCompare(a.publishedAt ?? a.createdAt),
  );
}

export function PublicRecipesPage() {
  const [recipes, setRecipes] = useState<RecipeSummary[]>([]);
  const { matches, searchProps } = useRecipeSearch(recipes);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const isMountedRef = useRef(true);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);

  const loadRecipes = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const data = await listPublicRecipes();
      if (!isMountedRef.current) return;
      setRecipes(sortNewestPublishedFirst(data));
    } catch (err) {
      if (!isMountedRef.current) return;
      const message = err instanceof Error ? err.message : 'Unable to load public recipes.';
      setError(message);
    } finally {
      if (isMountedRef.current) {
        setIsLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    void loadRecipes();
  }, [loadRecipes]);

  if (isLoading) {
    return (
      <section>
        <div className="page-header">
          <div className="page-header-text">
            <h1 className="page-title">Other recipes</h1>
            <p className="page-subtitle">Public recipes shared by cooks, newest published first.</p>
          </div>
        </div>
        <LoadingState message="Loading public recipes…" />
      </section>
    );
  }

  if (error) {
    return (
      <section>
        <div className="page-header">
          <div className="page-header-text">
            <h1 className="page-title">Other recipes</h1>
            <p className="page-subtitle">Public recipes shared by cooks, newest published first.</p>
          </div>
        </div>
        <ErrorState
          title="Couldn't load public recipes"
          message={error}
          onRetry={() => void loadRecipes()}
        />
      </section>
    );
  }

  return (
    <section>
      <div className="page-header">
        <div className="page-header-text">
          <h1 className="page-title">Other recipes</h1>
          <p className="page-subtitle">Public recipes shared by cooks, newest published first.</p>
        </div>
      </div>

      {recipes.length > 0 && <RecipeSearch {...searchProps} />}
      {recipes.length === 0 ? (
        <EmptyState
          title="No public recipes yet"
          description="When cooks publish a recipe publicly, it will appear here."
        />
      ) : matches.length > 0 ? (
        <ul className="recipe-grid" aria-label="Other recipes list">
          {matches.map((recipe) => (
            <li key={recipe.recipeId}>
              <Link
                to={`/recipes/${encodeURIComponent(recipe.recipeId)}`}
                state={{ readOnly: !recipe.isOwner }}
                className="recipe-card"
              >
                <div className="recipe-card-top">
                  <h2 className="recipe-card-title">{recipe.title}</h2>
                  {recipe.isOwner ? (
                    <span className="readonly-pill">Your recipe</span>
                  ) : (
                    <span className="readonly-pill">Read-only</span>
                  )}
                </div>
                <div className="recipe-card-meta">
                  {recipe.publishedAt && (
                    <time dateTime={recipe.publishedAt}>
                      Published {formatRecipeDate(recipe.publishedAt)}
                    </time>
                  )}
                  {!recipe.publishedAt && (
                    <time dateTime={recipe.createdAt}>{formatRecipeDate(recipe.createdAt)}</time>
                  )}
                </div>
              </Link>
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}
