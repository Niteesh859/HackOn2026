import { useRef, useState } from 'react';
import type { RecipeSummary } from '../types/recipe';

function normalize(value: string) {
  return value.normalize('NFC').toLowerCase().trim().replace(/\s+/g, ' ');
}

export function useRecipeSearch(recipes: RecipeSummary[]) {
  const [query, setQuery] = useState('');
  const term = normalize(query);
  const matches = term ? recipes.filter(({ title }) => normalize(title).includes(term)) : recipes;
  return { matches, searchProps: { query, setQuery, count: matches.length } };
}

interface SearchProps {
  query: string;
  setQuery: (query: string) => void;
  count: number;
}

export function RecipeSearch({ query, setQuery, count }: SearchProps) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <div className="recipe-search" role="search">
      <div className="recipe-search-field">
        <svg aria-hidden="true" width="19" height="19" viewBox="0 0 24 24" fill="none"
          stroke="currentColor" strokeWidth="2" strokeLinecap="round">
          <circle cx="10" cy="10" r="7" />
          <path d="m15 15 6 6" />
        </svg>
        <input ref={input} className="field-input" type="search" aria-label="Search recipes by title"
          placeholder="Search recipes by title" value={query} onChange={(e) => setQuery(e.target.value)} />
        {query && (
          <button type="button" onClick={() => { setQuery(''); input.current?.focus(); }}>Clear</button>
        )}
      </div>
      <div className="field-hint" role="status">
        {query.trim() && (count === 0 ? 'No matching recipes. Try another title.' :
          count === 1 ? '1 recipe found' : count + ' recipes found')}
      </div>
    </div>
  );
}
