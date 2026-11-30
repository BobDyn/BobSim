/** Application controls: library choice and shared density live at this boundary. */
import { Button as BlueprintButton, Checkbox as BlueprintCheckbox } from '@blueprintjs/core';
import type { ComponentProps } from 'react';

export function Button(props: ComponentProps<typeof BlueprintButton>) {
  return <BlueprintButton type="button" {...props} />;
}

export function Checkbox(props: ComponentProps<typeof BlueprintCheckbox>) {
  return <BlueprintCheckbox {...props} />;
}
