import { IsNotEmpty, IsString, MinLength } from 'class-validator';

export class RejectSchoolDto {
  @IsString()
  @IsNotEmpty()
  // Same minimum as the Super Admin screen: enough to tell the school what to fix.
  @MinLength(10, { message: 'Please give a reason of at least 10 characters' })
  reason: string;
}
