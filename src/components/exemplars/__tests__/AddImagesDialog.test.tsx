/** @vitest-environment jsdom */
import { render, screen, fireEvent, cleanup, waitFor } from '@testing-library/react';
import { describe, it, expect, vi, afterEach, beforeEach } from 'vitest';

vi.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (k: string) => k }),
}));
const notify = vi.fn();
vi.mock('../../../contexts/FeedbackContext', () => ({ useNotify: () => notify }));
const upload = vi.fn();
vi.mock('../../../services/exemplarImagesService', async (orig) => ({
  ...(await orig<typeof import('../../../services/exemplarImagesService')>()),
  uploadExemplarImages: (...a: unknown[]) => upload(...a),
}));

import AddImagesDialog from '../AddImagesDialog';

afterEach(cleanup);
beforeEach(() => { upload.mockReset(); notify.mockReset(); });

function setup() {
  const onUploaded = vi.fn();
  const onClose = vi.fn();
  render(<AddImagesDialog workId="w1" exemplarId="e1" authToken="tok" onUploaded={onUploaded} onClose={onClose} />);
  return { onUploaded, onClose };
}

const files = () => [new File(['a'], 'a.jpg', { type: 'image/jpeg' }), new File(['b'], 'b.jpg', { type: 'image/jpeg' })];

describe('AddImagesDialog (#888)', () => {
  it('saadab failid koos liigi ja kärbitud viitega', async () => {
    const m = { revision: 2, images: [], imports: {} };
    upload.mockResolvedValue(m);
    const { onUploaded } = setup();
    fireEvent.change(screen.getByLabelText('exemplarImages.editor.sourceKind'), { target: { value: 'url' } });
    fireEvent.change(screen.getByLabelText('exemplarImages.editor.uploadRef'), { target: { value: ' https://x ' } });
    const fs = files();
    fireEvent.change(screen.getByTestId('exemplar-upload-input'), { target: { files: fs } });
    await waitFor(() => expect(onUploaded).toHaveBeenCalledWith(m));
    expect(upload).toHaveBeenCalledWith('w1', 'e1', fs, { kind: 'url', ref: 'https://x' }, 'tok');
  });

  it('tühi viide → allikas ilma ref-ita', async () => {
    upload.mockResolvedValue({ revision: 2, images: [], imports: {} });
    setup();
    fireEvent.change(screen.getByTestId('exemplar-upload-input'), { target: { files: files() } });
    await waitFor(() => expect(upload).toHaveBeenCalled());
    expect(upload.mock.calls[0][3]).toEqual({ kind: 'photo' });
  });

  it('tõrge → onUploaded ei kutsuta, dialoog jääb lahti', async () => {
    upload.mockRejectedValue(new Error('x'));
    const { onUploaded } = setup();
    fireEvent.change(screen.getByTestId('exemplar-upload-input'), { target: { files: files() } });
    await waitFor(() => expect(notify).toHaveBeenCalled());
    expect(onUploaded).not.toHaveBeenCalled();
    expect(screen.getByTestId('add-images-dialog')).toBeTruthy();
  });
});
