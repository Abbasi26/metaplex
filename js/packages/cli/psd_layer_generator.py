#python janeApe.py
#Created by Conor Holds | twitter.com/ConorHolds

#### NOTES ABOUT THIS SCRIPT ####
#Requires a PSD file containing all possible variants of the art you want to generate. 
# All layers in the PSD file should be hidden before running this script.


#### PACKAGE IMPORTS ####
from psd_tools import PSDImage
import random
import csv
import os
import time
import json
from io import BytesIO
import sys, getopt

from psd_tools.psd.image_resources import LayerGroupEnabledIDs
####~~~ END OF PACKAGE IMPORTS ~~~####



def resolve_layers(psd, layer, sub_layer=None):
    """Select layers without changing visibility."""
    matches = [item for item in psd if item.name == layer]
    if not matches:
        raise InvalidLayerError(f'layer {layer!r} was not found.')
    if len(matches) > 1:
        raise InvalidLayerError(f'layer {layer!r} is ambiguous; use unique layer names.')
    group_layer = matches[0]
    if group_layer.is_group():
        if sub_layer:
            children = [item for item in group_layer if item.name == sub_layer]
            if not children:
                raise InvalidLayerError(
                    f'layer {layer!r} has no sub-layer {sub_layer!r}.'
                )
            if len(children) > 1:
                raise InvalidLayerError(
                    f'sub-layer {sub_layer!r} in layer {layer!r} is ambiguous; '
                    'use unique sub-layer names within the group.'
                )
            return (children[0], group_layer)
        return (*group_layer, group_layer)
    return (group_layer,)


def showLayers(psd, layer, sub_layer=None):
    print("Setting layer to visible - " + str(layer), str(sub_layer))
    for item in resolve_layers(psd, layer, sub_layer):
        item.visible = True
    return psd


class OutputExistsError(Exception):
    pass


class InvalidTraitsError(Exception):
    pass


class InvalidLayerError(Exception):
    pass


def saveImage(psd, individualImageNumber, outputFolder):
    image = psd.composite(force = True)
    nameForImage = str(individualImageNumber) + ".png"
    pathForImage = os.path.join(outputFolder, nameForImage)
    data = BytesIO()
    image.save(data, format='PNG')
    try:
        output = open(pathForImage, 'xb')
    except FileExistsError:
        raise OutputExistsError(pathForImage) from None
    with output:
        output.write(data.getbuffer())
    return


class TraitObject(dict):
    def __init__(self, pairs):
        super().__init__()
        self.duplicate_field = None
        for key, value in pairs:
            if key in self and self.duplicate_field is None:
                self.duplicate_field = key
            self[key] = value


##The main image creation step##
def createImages (photoshop_file, traits_file, output_dir, effects_layer, offset):
    try:
        with open(traits_file, 'rb') as f:
            data = json.load(f, object_pairs_hook=TraitObject)
    except json.JSONDecodeError as error:
        raise InvalidTraitsError(
            f'malformed JSON at line {error.lineno}, column {error.colno}.'
        ) from None
    except UnicodeError:
        raise InvalidTraitsError('could not decode the JSON file.') from None
    except OSError as error:
        raise InvalidTraitsError(f'could not read the file: {error.strerror}.') from None
    if not isinstance(data, list):
        raise InvalidTraitsError('expected a JSON array of trait objects.')
    selected_traits = data[offset:]
    for number, row in enumerate(selected_traits, start=offset):
        if not isinstance(row, dict):
            raise InvalidTraitsError(f'entry at index {number} must be a JSON object.')
        if row.duplicate_field is not None:
            raise InvalidTraitsError(
                f'entry at index {number} has duplicate field {row.duplicate_field!r}.'
            )

    # Refuse the full batch before rendering if any selected output exists.
    for number in range(offset, offset + len(selected_traits)):
        target = os.path.join(output_dir, f'{number}.png')
        if os.path.lexists(target):
            raise OutputExistsError(target)
    first_psd = PSDImage.open(photoshop_file) if selected_traits else None
    if first_psd is not None:
        # Validate all active selections before saving any PNG. Validation does
        # not change visibility; the first PSD remains untouched for rendering.
        for number, row in enumerate(selected_traits, start=offset):
            for layer, value in row.items():
                if layer == 'id' or value == 'No Traits':
                    continue
                try:
                    resolve_layers(first_psd, layer, value)
                except InvalidLayerError as error:
                    raise InvalidTraitsError(f'entry at index {number}: {error}') from None
        if effects_layer:
            try:
                resolve_layers(first_psd, effects_layer)
            except InvalidLayerError as error:
                raise InvalidLayerError(f'effects selection: {error}') from None

    os.makedirs(output_dir, exist_ok=True)
    individual_image_number = offset
    for data_set in selected_traits:
        psd = first_psd if individual_image_number == offset else PSDImage.open(photoshop_file)

        print("Starting to create image number: " + str(individual_image_number))
   
        for val in data_set.items():
            if val[0] != "id" and val[1] != "No Traits":
                psd = showLayers(psd, val[0], val[1])
        if effects_layer:
            psd = showLayers(psd, effects_layer, None)
     
        saveImage(psd, individual_image_number, output_dir)
        
        print("Finished creating image number: " + str(individual_image_number))
        print("-----------------------------------------------------")
        individual_image_number += 1

####~~~ END OF GENERATIVE ART FUNCTIONS ~~~####


#### THE MAIN PROGRAM ####
def main(photoshop_file, output_dir, traits_file, effects_layer, offset):  
    createImages (photoshop_file, traits_file, output_dir, effects_layer, offset)
    return print('Program Completed')

####~~~ END THE MAIN PROGRAM ~~~####


#### RUN THE PROGRAM ####
if __name__ == "__main__":
    argv = sys.argv[1:]
    photoshop_file = ''
    output_dir = ''
    traits_file = ''
    offset = 0
    effects_layer = None
    if len(argv) == 0:
        print('psd_layer_generator.py -p <psd> -o <output directory> -t <traits json> -e <effects layer> -n <offset>')
        sys.exit(2)
    try:
        opts, args = getopt.getopt(argv,"hp:o:t:e:n:")
    except getopt.GetoptError:
        print('psd_layer_generator.py -p <psd> -o <output directory> -t <traits json> -e <effects layer> -n <offset>')
        sys.exit(2)
    for opt, arg in opts:
        if opt == '-h':
            print('psd_layer_generator.py -p <psd> -o <output directory> -t <traits json> -e <effects layer> -n <offset>')
            sys.exit()
        elif opt in ("-p"):
            photoshop_file = arg
        elif opt in ("-o"):
            output_dir = arg
        elif opt in ("-t"):
            traits_file = arg
        elif opt in ("-e"):
            effects_layer = arg
        elif opt in ("-n"):
            try:
                offset = int(arg)
                if offset < 0:
                    raise ValueError
            except ValueError:
                print('Expected a non-negative integer for -n.', file=sys.stderr)
                sys.exit(2)
    try:
        main(photoshop_file, output_dir, traits_file, effects_layer, offset)
    except InvalidTraitsError as error:
        print(f'Invalid traits JSON: {error}', file=sys.stderr)
        sys.exit(2)
    except InvalidLayerError as error:
        print(f'Invalid PSD selection: {error}', file=sys.stderr)
        sys.exit(2)
    except OutputExistsError as error:
        print(f'Output already exists: {error}. Choose a new output directory or use -n to select an unused output range.', file=sys.stderr)
        sys.exit(1)