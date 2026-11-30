import React from 'react';
import { hideImage } from '../../store/actions/imageDialog';
import { useStore } from '../../store/store';
import { FiX } from 'react-icons/fi';
import {
  imageDialogBackdropClass,
  imageDialogCloseClass,
  imageDialogFrameClass,
  imageDialogImageClass,
} from '../../utils/imageDialogLayout';

const ImageDialog = () => {
  const [state, dispatch] = useStore();
  const { imageDialog } = state;
  if (imageDialog.imgURL.length == 0) {
    return <></>;
  }

  const dismiss = () => hideImage()(dispatch);

  return (
    <div className={imageDialogBackdropClass()} onClick={dismiss}>
      {/* Frame stops propagation so tapping the photo itself does not dismiss;
          empty backdrop above/below does. */}
      <div
        className={imageDialogFrameClass()}
        onClick={(e) => e.stopPropagation()}
      >
        <img
          src={imageDialog.imgURL}
          className={imageDialogImageClass()}
          alt="Event flyer"
        />
        <button
          type="button"
          aria-label="Close"
          onClick={dismiss}
          className={imageDialogCloseClass()}
        >
          <FiX className="w-5 h-5 lg:w-6 lg:h-6" />
        </button>
      </div>
    </div>
  );
};

export default ImageDialog;
