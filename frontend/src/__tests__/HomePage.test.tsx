import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it } from 'vitest';

import App from '../App';
import { setLocale } from '../i18n';

describe('App landing page', () => {
  beforeEach(() => {
    window.localStorage.clear();
    setLocale('fr');
  });

  it('renders all four surfaces in French by default and toggles to English', () => {
    render(
      <MemoryRouter initialEntries={['/']}>
        <App />
      </MemoryRouter>,
    );

    expect(
      screen.getByRole('heading', {
        name: /Relier les hôpitaux aux donneurs compatibles à proximité/i,
      }),
    ).toBeInTheDocument();
    expect(screen.getByText('Espace Donneur')).toBeInTheDocument();
    expect(screen.getByText('Demande Familiale')).toBeInTheDocument();
    expect(screen.getByText('Console Hôpital')).toBeInTheDocument();
    expect(screen.getByText('Portail Admin')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Changer de langue/i }));

    expect(
      screen.getByRole('heading', {
        name: /Connecting hospitals with compatible nearby donors/i,
      }),
    ).toBeInTheDocument();
  });
});
