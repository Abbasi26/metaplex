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



def showLayers(psd, layer, sub_layer=None):
    print("Setting layer to visible - " + str(layer), str(sub_layer))

    group_layer = next(filter(lambda x: x.name == layer, psd))
    if group_layer.is_group():
        if sub_layer:
            group_child_layer = next(filter(lambda x: x.name == sub_layer, group_layer))
            group_child_layer.visible = True
        else:
            for layer in group_layer:
                layer.visible = True
    group_layer.visible = True

    return psd


class OutputExistsError(Exception):
    pass


class InvalidTraitsError(Exception):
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


##The main image creation step##
def createImages (photoshop_file, traits_file, output_dir, effects_layer, offset):
    try:
        with open(traits_file, 'rb') as f:
            data = json.load(f)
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

    # Refuse the full batch before rendering if any selected output exists.
    for number in range(offset, offset + len(selected_traits)):
        target = os.path.join(output_dir, f'{number}.png')
        if os.path.lexists(target):
            raise OutputExistsError(target)
    os.makedirs(output_dir, exist_ok=True)
    individual_image_number = offset
    for data_set in selected_traits:
        psd = PSDImage.open(photoshop_file)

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
    except OutputExistsError as error:
        print(f'Output already exists: {error}. Choose a new output directory or use -n to select an unused output range.', file=sys.stderr)
        sys.exit(1)