python step2_render_heatmap.py 000b8258-0e4a-5d78-8187-e1c5621492be --vmin -0.08 --vmax 0.48 --bottom-height 0.5 --left-width 1.5 --right-width 2.2 
python step2_render_heatmap.py 01bd10c4-0849-5ad8-a874-3be804541e00 --vmin -0.08 --vmax 0.48 --bottom-height 1.5 --left-width 1.8 --right-width 1.6 
python step3_merge_imgs.py \
--colorbar-position 4680 1420 \
--clim 0 0.2 \
--colorbar-length 1100 \
--colorbar-thickness 70 \
--colorbar-gap 100 \
--column-gap 280 \
--label-gap 280