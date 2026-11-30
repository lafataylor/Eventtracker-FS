import React from 'react';
import { hideImage } from '../../store/actions/imageDialog';
import { useStore } from '../../store/store';
import { FiX } from 'react-icons/fi';
import {
  imageDialogCloseRowClass,
  imageDialogImageClass,
  imageDialogImageWrapClass,
  imageDialogPanelClass,
} from '../../utils/imageDialogLayout';

const ImageDialog = () => {
  const [state, dispatch] = useStore();
  const { imageDialog } = state;
  if (imageDialog.imgURL.length == 0) {
    return <></>;
  }

  return (
    <div
      className="fixed top-0 left-0 z-30 flex justify-center items-center w-[100vw] h-[100vh] backdrop-blur-sm"
      onClick={() => hideImage()(dispatch)}
    >
      <div
        className={imageDialogPanelClass()}
        onClick={(e) => e.stopPropagation()}
      >
        <div className={imageDialogCloseRowClass()}>
          <FiX
            onClick={() => hideImage()(dispatch)}
            className="flex justify-end w-5 h-5 lg:w-7 lg:h-7 hover:cursor-pointer text-mist-white"
          />
        </div>
        <div className={imageDialogImageWrapClass()}>
          <img
            src={imageDialog.imgURL}
            className={imageDialogImageClass()}
            alt="Event flyer"
          />
        </div>
      </div>
    </div>
  );
};

export default ImageDialog;
