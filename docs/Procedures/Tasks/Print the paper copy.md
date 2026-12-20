Prints the paper copy that [Write the paper copy](Write%20the%20paper%20copy.md) put on the plain stick, then removes it from the stick. It is encrypted under the vault passphrase, so it may pass through a computer with a printer.

## Needs
- The plain stick with the folder `paper`.
- A Linux computer with a printer and a web browser, such as the owner's desktop.
- An envelope for the pages.

## Steps
1. Mount the plain stick at `/mnt/transfer`, as in [Prepare a plain stick](Prepare%20a%20plain%20stick.md#using-it). The files belong to root and are 0600: copy the page into your home to open it:
   ```
   sudo install -o "$USER" -m 0600 /mnt/transfer/paper/paper.html ~/paper.html
   ```
2. Open `~/paper.html` in the browser and print it, on one side of the paper, with no scaling, so the QR codes stay sharp.
3. Check the print: every page is there, every line of text is readable to its end, and no QR code is cut off or smudged. Print again when one is.
4. Remove the copies:
   ```
   rm ~/paper.html
   sudo rm -r /mnt/transfer/paper
   sudo umount /mnt/transfer
   ```
   Remove a file of the print queue as well, if the printer left one, and close the browser.
5. Write on the first page the date and *paper copy of the offline vault of `<domain>`*, and put the pages in the envelope.

## Done when
The pages are printed and checked, in the envelope, and the folder `paper` is gone from the plain stick. Before the paper goes off-site, [check it](Check%20the%20paper%20copy.md) when it is the first paper copy of the vault.
